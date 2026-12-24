from odoo import models, fields, api


class DonVi(models.Model):
    _name = 'don_vi'
    _description = 'Bảng chứa thông tin đơn vị'
    _rec_name = 'ten_don_vi'

    ma_don_vi = fields.Char("Mã đơn vị", required=True)
    ten_don_vi = fields.Char("Tên đơn vị", required=True)

    truong_phong_id = fields.Many2one(
        'nhan_vien',
        string="Trưởng phòng"
    )

    cap_tren_id = fields.Many2one(
        'nhan_vien',
        string="Cấp trên trực tiếp"
    )

    giam_doc_id = fields.Many2one(
        'nhan_vien',
        string="Giám đốc phê duyệt"
    )
