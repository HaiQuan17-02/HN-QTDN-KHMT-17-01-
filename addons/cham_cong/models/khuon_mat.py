# -*- coding: utf-8 -*-
import json
import math
from odoo import api, fields, models
from odoo.exceptions import ValidationError


class KhuonMat(models.Model):
    _name = 'cham_cong.khuon_mat'
    _description = 'Mẫu khuôn mặt nhân viên'
    _order = 'employee_id asc, create_date desc'

    employee_id = fields.Many2one('hr.employee', string='Nhân viên', required=True, ondelete='cascade', index=True)
    ma_nv = fields.Char('Mã NV', compute='_compute_ma_nv', store=True)
    goc_chup = fields.Selection(
        [('chinh_dien', 'Chính diện'), ('trai', 'Hơi nghiêng trái'), ('phai', 'Hơi nghiêng phải')],
        string='Góc chụp', default='chinh_dien', required=True,
    )
    descriptor_json = fields.Text('Vector đặc trưng (128 số)', required=True)
    anh_mau = fields.Image('Ảnh mẫu', max_width=512, max_height=512)
    active = fields.Boolean('Hoạt động', default=True)
    create_date = fields.Datetime('Ngày đăng ký', readonly=True)

    @api.depends('employee_id.barcode')
    def _compute_ma_nv(self):
        for rec in self:
            rec.ma_nv = rec.sudo().employee_id.barcode or (f'EMP{rec.employee_id.id:03d}' if rec.employee_id else '')

    def get_descriptor_list(self):
        self.ensure_one()
        try:
            vec = json.loads(self.descriptor_json or '[]')
            if isinstance(vec, list) and len(vec) == 128:
                return [float(x) for x in vec]
        except (ValueError, TypeError):
            pass
        return []

    @api.model
    def _get_threshold(self, key='cham_cong.face_threshold', default=0.50):
        raw = self.env['ir.config_parameter'].sudo().get_str(key)
        if not raw and key != 'cham_cong.face_threshold':
            raw = self.env['ir.config_parameter'].sudo().get_str('cham_cong.face_threshold')
        try:
            return float(raw) if raw else default
        except (TypeError, ValueError):
            return default

    @api.model
    def find_duplicate_employee(self, vectors, exclude_employee_id=None, threshold=None):
        """Kiểm tra xem bất kỳ vector nào trong danh sách có trùng với nhân viên KHÁC không."""
        if not vectors:
            return None, None
        if threshold is None:
            # Duplicate check slightly stricter against duplicates (0.50 default)
            threshold = self._get_threshold('cham_cong.duplicate_face_threshold', 0.50)

        domain = [('active', '=', True), ('employee_id.active', '=', True)]
        if exclude_employee_id:
            domain.append(('employee_id', '!=', int(exclude_employee_id)))
        others = self.sudo().search(domain)
        if not others:
            return None, None

        other_vecs = []
        for s in others:
            v = s.get_descriptor_list()
            if len(v) == 128:
                other_vecs.append((s.employee_id, v))

        best_emp = None
        best_dist = 999.0
        for q_raw in vectors:
            if not q_raw or len(q_raw) != 128:
                continue
            q = [float(x) for x in q_raw]
            for emp, vec in other_vecs:
                dist = math.sqrt(sum((a - b) * (a - b) for a, b in zip(q, vec)))
                if dist < best_dist:
                    best_dist = dist
                    best_emp = emp

        if best_emp and best_dist <= threshold:
            return best_emp, round(best_dist, 4)
        return None, (round(best_dist, 4) if best_emp else None)

    @api.constrains('descriptor_json', 'employee_id', 'active')
    def _check_unique_face_per_employee(self):
        for rec in self:
            if not rec.active or not rec.employee_id:
                continue
            vec = rec.get_descriptor_list()
            if len(vec) != 128:
                raise ValidationError('Vector khuôn mặt không hợp lệ (cần đúng 128 chiều).')
            dup_emp, dup_dist = self.find_duplicate_employee([vec], exclude_employee_id=rec.employee_id.id)
            if dup_emp:
                code = dup_emp.barcode or f'EMP{dup_emp.id:03d}'
                raise ValidationError(
                    f'Khuôn mặt này đã được đăng ký cho nhân viên {dup_emp.name} ({code}) '
                    f'(khoảng cách: {dup_dist}). Mỗi khuôn mặt chỉ được đăng ký cho 1 nhân viên duy nhất!'
                )

    @api.model
    def match_descriptor_ex(self, query_vec, threshold=None):
        """So khớp vector 128 chiều (khoảng cách Euclid) và báo rõ lý do khi không khớp.

        Trả về dict: employee, dist, confidence, reason
        reason: ok | no_samples | too_far | ambiguous | invalid
        """
        result = {'employee': None, 'dist': None, 'confidence': 0.0, 'reason': 'invalid'}
        if not query_vec or len(query_vec) != 128:
            return result
        if threshold is None:
            threshold = self._get_threshold('cham_cong.face_threshold', 0.55)

        q = [float(x) for x in query_vec]
        samples = self.sudo().search([('active', '=', True), ('employee_id.active', '=', True)])
        best_per_emp = {}
        for sample in samples:
            vec = sample.get_descriptor_list()
            if len(vec) != 128:
                continue
            dist = math.sqrt(sum((a - b) * (a - b) for a, b in zip(q, vec)))
            emp = sample.employee_id
            if emp.id not in best_per_emp or dist < best_per_emp[emp.id][0]:
                best_per_emp[emp.id] = (dist, emp)
        if not best_per_emp:
            result['reason'] = 'no_samples'
            return result

        ranked = sorted(best_per_emp.values(), key=lambda item: item[0])
        best_dist, best_emp = ranked[0]
        result['dist'] = round(best_dist, 4)
        if best_dist > threshold:
            result['reason'] = 'too_far'
            return result
        # Một khuôn mặt chỉ được thuộc về MỘT nhân viên: nếu có người thứ hai gần ngang thì từ chối.
        if len(ranked) > 1 and ranked[1][0] <= threshold and (ranked[1][0] - best_dist) < 0.04:
            result['reason'] = 'ambiguous'
            return result
        result['employee'] = best_emp
        result['confidence'] = max(0.0, min(100.0, round((1.0 - best_dist / (threshold * 1.6)) * 100.0, 1)))
        result['reason'] = 'ok'
        return result

    @api.model
    def match_descriptor(self, query_vec, threshold=None):
        """Giữ tương thích: trả về (nhân viên, khoảng cách, độ tin cậy %)."""
        res = self.match_descriptor_ex(query_vec, threshold=threshold)
        return res['employee'], res['dist'], res['confidence']
