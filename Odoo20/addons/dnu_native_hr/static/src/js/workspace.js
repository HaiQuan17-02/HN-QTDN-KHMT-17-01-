/** @odoo-module **/
import { Component, proxy, signal, onWillStart, onWillUnmount, useProps } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardActionServiceProps } from "@web/webclient/actions/action_plugin";

const PAGES = {
    overview:["Tổng quan","fa-th-large"], attendance:["Bảng công ngày","fa-clock-o"],
    schedule:["Lịch phân ca","fa-calendar"], monthly:["Tổng hợp tháng","fa-bar-chart"],
    requests:["Đơn từ","fa-file-text-o"], camera:["Chấm công","fa-camera"],
    hr:["Hồ sơ nhân viên","fa-users"], accounts:["Quản lý tài khoản","fa-user-circle"],
    history:["Lịch sử khuôn mặt","fa-history"], review:["Đối soát phòng ban","fa-check-square-o"],
    payroll:["Lương doanh nghiệp","fa-money"], personal:["Lương của tôi","fa-credit-card"],
    director:["Điều hành doanh nghiệp","fa-dashboard"], insights:["Báo cáo điều hành","fa-pie-chart"],
    notifications:["Thông báo","fa-bell-o"], chat:["DNU AI","fa-commenting-o"],
};
const SHIFTS=[["hanh_chinh","Hành chính"],["sang","Ca sáng"],["chieu","Ca chiều"],["toi","Ca tối"]];
const STAGES={none:"Chưa lập",draft:"Nháp · Đối soát",waiting:"Chờ Giám đốc",approved:"Đã ký · Chưa gửi",published:"Đã gửi",disputed:"Có thắc mắc",acknowledged:"Đã đối chiếu",paid:"Đã ghi nhận phát lương",cancelled:"Đã hủy",legacy:"Phiếu cũ"};
const REVIEW={new:"Chưa trình",staff_return:"Trả Kế toán viên",chief:"Chờ Kế toán trưởng",chief_return:"Trả Kế toán trưởng",director:"Chờ Giám đốc",approved:"Đã xác nhận"};
const STATUS={dung_gio:"Đúng giờ",di_muon:"Đi muộn",ve_som:"Về sớm",nghi_co_phep:"Nghỉ có phép",nghi_khong_phep:"Nghỉ không phép",thieu_cong:"Thiếu công",nua_ngay:"Nửa ngày công"};
const MONEY=[["luong_co_ban","Lương cơ bản"],["luong_theo_cong","Lương theo công"],["tong_phu_cap","Phụ cấp"],["tien_tang_ca","Tăng ca"],["tong_khen_thuong","Thưởng"],["tien_bao_hiem","Bảo hiểm"],["thue_tncn","Thuế TNCN"],["tong_khau_tru","Khấu trừ"],["thuc_linh","Thực lĩnh"]];
const empty=()=>({people:[],rows:[],plans:[],tickets:[]});
const number=v=>Number.isFinite(Number(v))?Number(v):0;
const localDay=(d=new Date())=>new Intl.DateTimeFormat("sv-SE",{timeZone:"Asia/Ho_Chi_Minh",year:"numeric",month:"2-digit",day:"2-digit"}).format(d);
const addDay=(day,n)=>{const d=new Date(day+"T12:00:00+07:00");d.setUTCDate(d.getUTCDate()+n);return localDay(d)};
const norm=s=>String(s??"").normalize("NFD").replace(/[\u0300-\u036f]/g,"").replace(/đ/gi,"d").toLowerCase();
const text=v=>String(v??"");
const safeCsv=v=>{let s=text(v);if(typeof v==="string"&&/^[=+@\-\t\r]/.test(s))s="'"+s;return '"'+s.replace(/"/g,'""')+'"'};
const splitDate=v=>v?String(v).split("-").reverse().join("/"):"—";
// DNU_MODERN_V4: analytics use only the responses already authorized by Odoo.
const DNU_COLORS = ["#2563eb","#0d9488","#7c3aed","#f59e0b","#db5274","#64748b","#0891b2","#65a30d","#9333ea"];
const dnuList = value => Array.isArray(value) ? value : [];
const dnuNum = value => Math.max(0, number(value));
const dnuSum = (rows, accessor) => rows.reduce((total, row) => total + dnuNum(accessor(row)), 0);
function dnuRank(items) {
    const max = Math.max(1, ...items.map(x => dnuNum(x.value)));
    return items.map((x,i) => ({...x, color:x.color || DNU_COLORS[i%DNU_COLORS.length],
        pct:Math.min(100, dnuNum(x.value)/max*100)}));
}
function dnuGroup(items, key, value = () => 1) {
    const map = new Map();
    for (const item of items) {
        const label = String(key(item) || "Chưa phân loại");
        map.set(label, (map.get(label)||0) + number(value(item)));
    }
    return dnuRank([...map].sort((a,b)=>b[1]-a[1]||a[0].localeCompare(b[0],"vi"))
        .map(([label,value])=>({label,value})));
}
function dnuDonut(confirmed,draft) {
    const total = confirmed+draft;
    const pct = total ? confirmed/total*100 : 0;
    return {confirmed,draft,total,pct:Math.round(pct),
        background:total ? "conic-gradient(#0d9488 0% "+pct+"%, #f59e0b "+pct+"% 100%)" : "#e7edf5"};
}
function dnuAttendance(data,day,today,match) {
    const month=String(day||"").slice(0,7);
    const start=month+"-01";
    const end=String(today||day)<day?String(today):day;
    const people=dnuList(data.people).filter(match);
    const peopleIds=new Set(people.map(p=>p.id));
    const personById=new Map(people.map(p=>[p.id,p]));
    const visible = r=>peopleIds.has(r.e);
    const active=people.filter(p=>p.active===true);
    const rows=dnuList(data.rows).filter(r=>visible(r)&&r.d>=start&&r.d<=end);
    const daily=rows.filter(r=>r.d===day);
    const entered=new Set(daily.filter(r=>r.a).map(r=>r.e));
    const working=new Set(daily.filter(r=>r.a&&!r.b).map(r=>r.e));
    const late=new Set(daily.filter(r=>r.status==="di_muon").map(r=>r.e));
    const planned=new Set(dnuList(data.plans).filter(r=>visible(r)&&r.d===day).map(r=>r.e));
    const unrecorded=[...planned].filter(id=>!entered.has(id)).length;
    const pending=dnuList(data.tickets).filter(t=>visible(t)&&t.can_review).length;
    const ticketRows=dnuList(data.tickets).filter(t=>visible(t)&&t.d>=start&&t.d<=end);
    const ok=rows.filter(r=>r.ok), draft=rows.filter(r=>!r.ok);
    const days=[];
    if (/^\d{4}-\d{2}-\d{2}$/.test(day) && end>=start) {
        const count=Math.min(31,Math.max(0,Number(end.slice(-2))));
        const byDay=new Map();
        for (const r of rows) {
            if(!byDay.has(r.d))byDay.set(r.d,{confirmed:0,draft:0});
            byDay.get(r.d)[r.ok?"confirmed":"draft"]+=dnuNum(r.h);
        }
        for(let i=1;i<=count;i++){
            const date=month+"-"+String(i).padStart(2,"0");
            const v=byDay.get(date)||{confirmed:0,draft:0};
            days.push({date,label:String(i).padStart(2,"0"),...v,total:v.confirmed+v.draft});
        }
    }
    const maxHours=Math.max(1,...days.map(x=>x.total));
    const bars=days.map(d=>({...d,cHeight:d.confirmed/maxHours*100,dHeight:d.draft/maxHours*100}));
    return {
        month, start,end, rows:rows.length, people:people.length, active:active.length,
        entered:entered.size, working:working.size, late:late.size, pending, planned:planned.size, unrecorded,
        hours:dnuSum(ok,r=>r.h),draftHours:dnuSum(draft,r=>r.h),credits:dnuSum(ok,r=>r.units),
        overtime:dnuSum(ok,r=>r.ot),donut:dnuDonut(ok.length,draft.length),bars, maxHours,
        department:dnuGroup(active,p=>p.team),
        departmentHours:dnuGroup(ok,r=>personById.get(r.e)?.team,r=>r.h),
        shifts:dnuGroup(rows,r=>SHIFTS.find(s=>s[0]===r.s)?.[1]||r.s),
        ticketStatus:dnuGroup(ticketRows,r=>r.state),
        cards:[
            {label:"Nhân viên đang làm việc",value:active.length,sub:"Trong phạm vi quyền, hiện tại",glyph:"NV",tone:"blue"},
            {label:"Đã vào ca",value:entered.size,sub:"Ngày đang chọn",glyph:"✓",tone:"green"},
            {label:"Đang làm",value:working.size,sub:"Có giờ vào, chưa ra",glyph:"◷",tone:"violet"},
            {label:"Giờ công xác nhận",value:dnuSum(ok,r=>r.h),sub:"Trong kỳ đang xem",glyph:"H",tone:"teal"},
            {label:"Đi muộn",value:late.size,sub:"Nhân viên trong ngày",glyph:"!",tone:"orange"},
            {label:"Đơn chờ tôi duyệt",value:pending,sub:"Mọi kỳ, trong phạm vi quyền",glyph:"✉",tone:"rose"},
        ],
    };
}
function dnuPayAnalytics(payload,match) {
    const rows=dnuList(payload?.rows).filter(match);
    const stored=rows.filter(r=>r.stored&&r.stored.stage!=="cancelled");
    const stages=dnuGroup(stored,r=>STAGES[r.stored.stage]||"Phiếu cũ");
    const signed=["approved","published","disputed","acknowledged"];
    const unpaid=stored.filter(r=>signed.includes(r.stored.stage));
    const paid=stored.filter(r=>r.stored.stage==="paid");
    const waiting=stored.filter(r=>r.stored.stage==="waiting");
    return {month:payload?.month||"",employees:rows.length,slips:stored.length,
        stages,waiting:waiting.length,waitingMoney:waiting.reduce((s,r)=>s+number(r.stored.thuc_linh),0),
        signedMoney:unpaid.reduce((s,r)=>s+number(r.stored.thuc_linh),0),paidMoney:paid.reduce((s,r)=>s+number(r.stored.thuc_linh),0),
        department:dnuGroup(stored.filter(r=>signed.includes(r.stored.stage)||r.stored.stage==="paid"),r=>r.department,r=>r.stored.thuc_linh)};
}

// DNU_ELITE_V5: no synthetic series. Each chart is derived from the authorized response.
const v5Pct=(a,b)=>b>0?100*a/b:0;
const v5Round=n=>Math.round(n*10)/10;
const v5Count=(a,key)=>new Set(a.map(key)).size;
// DNU_LINE_HR_V8: a true zero-based line, never invent data to create variation.
function dnuV8Line(values,maxValue){
    const n=values.length, max=Math.max(1,number(maxValue));
    const points=values.map((d,i)=>({...d,x:(i+.5)*1000/Math.max(1,n),pct:Math.max(0,Math.min(100,number(d.value)*100/max))}));
    const coords=points.map(p=>p.x.toFixed(3)+","+(100-p.pct).toFixed(3));
    const path=coords.length?"M "+coords.join(" L "):"";
    const area=points.length?path+" L "+points.at(-1).x.toFixed(3)+",100 L "+points[0].x.toFixed(3)+",100 Z":"";
    return {points,path,area};
}
function v5Trend(days,mode,span){
    const fields={hours:"hours",records:"records",credit:"credit",draft:"draft",late:"late",people:"people"};
    const key=fields[mode]||"hours";
    const shown=span==="7"?days.slice(-7):days;
    const values=shown.map(d=>({...d,value:dnuNum(d[key])}));
    const peak=Math.max(0,...values.map(d=>d.value));
    const max=Math.max(1,peak);
    const maxDay=values.find(d=>d.value===peak&&peak>0)||null;
    const total=values.reduce((s,d)=>s+d.value,0);
    const recorded=values.filter(d=>d.records>0);
    const average=recorded.length?total/recorded.length:0;
    // Exact values retained, even when every recorded day has the same total.
    return {days:values.map(d=>({...d,pct:d.value/max*100,level:d.value===0?0:Math.max(1,Math.ceil(d.value/max*4))})),
       max,peak,maxDay,total,average,recorded:recorded.length,zero:values.filter(d=>!d.records).length};
}
function v5Admin(data,day,today,match){
    const a=dnuAttendance(data,day,today,match);
    const persons=dnuList(data.people).filter(match), ids=new Set(persons.map(p=>p.id));
    const rows=dnuList(data.rows).filter(r=>ids.has(r.e)&&r.d>=a.start&&r.d<=a.end);
    const byDate=new Map(), teams=new Map(), personTeam=new Map(persons.map(p=>[p.id,p.team||"Chưa phân phòng"]));
    const getTeam=label=>{if(!teams.has(label))teams.set(label,{label,active:0,records:0,confirmed:0,hours:0,late:0,incomplete:0,worked:new Set()});return teams.get(label)};
    for(const p of persons)if(p.active)getTeam(p.team||"Chưa phân phòng").active++;
    for(const r of rows){
        if(!byDate.has(r.d))byDate.set(r.d,[]);
        byDate.get(r.d).push(r);
        const t=getTeam(personTeam.get(r.e)||"Chưa phân phòng");
        t.records++; if(r.status==="di_muon")t.late++;
        if(r.a&&!r.b&&r.d<today)t.incomplete++;
        if(r.ok){t.confirmed++;t.hours+=dnuNum(r.h);t.worked.add(r.e);}
    }
    const days=a.bars.map(b=>{
        const rs=byDate.get(b.date)||[], confirmed=rs.filter(r=>r.ok);
        return {date:b.date,hours:b.confirmed,records:rs.length,credit:dnuSum(confirmed,r=>r.units),draft:rs.length-confirmed.length,
            late:rs.filter(r=>r.status==="di_muon").length,people:v5Count(rs.filter(r=>r.a),r=>r.e)};
    });
    const trows=[...teams.values()].map(t=>({...t,worked:t.worked.size,average:t.worked.size?t.hours/t.worked.size:0,
        rate:v5Pct(t.confirmed,t.records),lateRate:v5Pct(t.late,t.records)}));
    const durations=[{label:"0 giờ",value:0,color:"#94a3b8"},{label:"Trên 0 – dưới 8 giờ",value:0,color:"#ecad45"},{label:"Đúng 8 giờ",value:0,color:"#16a38f"},{label:"Trên 8 giờ",value:0,color:"#6679df"}];
    for(const r of rows.filter(r=>r.ok)){const h=dnuNum(r.h);durations[h===0?0:Math.abs(h-8)<1e-6?2:h<8?1:3].value++;}
    const completed=rows.filter(r=>r.a&&r.b);
    return {...a,days,teams:trows,lateRecords:rows.filter(r=>r.status==="di_muon").length,
        complete:completed.length,worked:v5Count(rows.filter(r=>r.ok),r=>r.e),
        durations:v5Ring(durations),hoursPerRecord:a.donut.confirmed?a.hours/a.donut.confirmed:0,
        pastOpen:rows.filter(r=>r.a&&!r.b&&r.d<today).length};
}
function v5Ring(items){
    const total=items.reduce((s,x)=>s+dnuNum(x.value),0);
    let pos=0;const parts=[];
    const values=items.map((x,i)=>{
        const pct=v5Pct(dnuNum(x.value),total),color=x.color||DNU_COLORS[i%DNU_COLORS.length],start=pos;
        pos+=pct;if(pct>0)parts.push(color+" "+start+"% "+pos+"%");
        return {...x,pct,color};
    });
    return {total,values,background:parts.length?"conic-gradient("+parts.join(",")+")":"#e8edf6"};
}
function v5Director(d){
    const attendance=d?.attendance||{},pay=d?.payroll||{},roster=dnuList(d?.roster);
    const days=dnuList(d?.trend).map(x=>({date:x.date,hours:dnuNum(x.hours),credit:dnuNum(x.credit),records:dnuNum(x.confirmed)+dnuNum(x.draft),draft:dnuNum(x.draft)}));
    const byTeam=new Map();
    for(const r of roster){
        const key=r.dept||"Chưa phân phòng";if(!byTeam.has(key))byTeam.set(key,{worked:0,planned:0,people:0});
        const t=byTeam.get(key);if(dnuNum(r.hours)>0)t.worked++;t.planned+=dnuNum(r.planned);t.people++;
    }
    const teams=dnuList(d?.teams).map(t=>{
        const r=byTeam.get(t.name)||{worked:0,planned:0,people:0};
        return {label:t.name,active:dnuNum(t.active),hours:dnuNum(t.confirmed_hours),worked:r.worked,planned:r.planned,
          average:r.worked?dnuNum(t.confirmed_hours)/r.worked:0,missing:dnuNum(t.missing),late:dnuNum(t.late),draft:dnuNum(t.draft)};
    });
    const risk=roster.map(r=>({...r,alerts:dnuNum(r.missing)+dnuNum(r.late)+dnuNum(r.incomplete)+dnuNum(r.draft)}))
        .filter(r=>r.alerts>0).sort((x,y)=>y.alerts-x.alerts||String(x.name).localeCompare(y.name,"vi")).slice(0,8);
    const stages=pay.stages||{},stageRing=v5Ring(Object.entries(stages).map(([key,value])=>({key,label:STAGES[key]||key,value})));
    return {days,teams,risk,confirmed:dnuNum(attendance.confirmed),draft:dnuNum(attendance.draft),missing:dnuNum(attendance.missing),
        late:dnuNum(attendance.late),credits:dnuNum(attendance.credit),hours:dnuNum(attendance.hours),
        signed: number(pay.signed_unpaid),paid:number(pay.paid),waiting:number(pay.waiting_total),stageRing,duplicates:dnuNum(pay.duplicates),
        staffWithRisk:roster.filter(r=>dnuNum(r.missing)+dnuNum(r.late)+dnuNum(r.incomplete)+dnuNum(r.draft)>0).length};
}
function v5Comparison(data){
    const departments=dnuList(data.departments).map(d=>({...d,cur:dnuNum(d.current?.hours),prev:dnuNum(d.previous?.hours)}));
    const m=Math.max(1,...departments.flatMap(d=>[d.cur,d.prev]));
    const sum=key=>departments.reduce((s,d)=>s+dnuNum(d[key]),0);
    const current=sum("cur"),previous=sum("prev");
    return {current,previous,change:previous?100*(current-previous)/previous:null,departments:departments.sort((a,b)=>b.cur-a.cur).map(d=>({...d,cp:d.cur/m*100,pp:d.prev/m*100,change:d.prev?(d.cur-d.prev)/d.prev*100:null})),
        planned:departments.reduce((s,d)=>s+dnuNum(d.current?.planned),0),covered:departments.reduce((s,d)=>s+dnuNum(d.current?.covered),0)};
}
function v5Payroll(payload,match){
    const rows=dnuList(payload.rows).filter(match), valid=rows.filter(r=>r.stored&&r.stored.stage!=="cancelled");
    const signed=["approved","published","disputed","acknowledged","paid"];
    const approved=valid.filter(r=>signed.includes(r.stored.stage));
    const paid=approved.filter(r=>r.stored.stage==="paid");
    const groups=new Map();
    for(const r of approved){
        const label=r.department||"Chưa phân phòng";
        if(!groups.has(label))groups.set(label,{label,value:0,n:0});
        const g=groups.get(label);g.value+=number(r.stored.thuc_linh);g.n++;
    }
    const net=approved.reduce((s,r)=>s+number(r.stored.thuc_linh),0);
    const stages={};for(const r of valid){const key=r.stored.stage||"legacy";stages[key]=(stages[key]||0)+1;}
    const ring=v5Ring(Object.entries(stages).map(([key,value])=>({key,label:STAGES[key]||key,value})));
    return {ring,slips:valid.length,employees:rows.length,approved:approved.length,paid:paid.length,net,average:approved.length?net/approved.length:0,
        issues:rows.filter(r=>r.stored?.stage==="disputed"||r.stored?.dnu_issue).length,
        groups:dnuRank([...groups.values()].sort((a,b)=>b.value-a.value)).map(g=>({...g,average:g.value/g.n,share:net>0?100*g.value/net:0}))};
}

class DnuWorkspace extends Component {
    props = useProps(standardActionServiceProps);
    setup() {
        this.action=useService("action");
        this.notification=useService("notification");
        this.video=signal.ref();
        this.stream=null;this.dead=false;this.seq=0;this.noticeTimer=null;this.noticeInFlight=false;
        this.shifts=SHIFTS;this.pages=PAGES;this.moneyFields=MONEY;
        const requested=this.props.action?.params?.page||"overview";
        this.state=proxy({
            emp10Pay:null,emp10PayBusy:false,emp10PayError:"",emp10ShowPay:false,emp10Date:"", page:requested==="chat"?"overview":PAGES[requested]?requested:"overview", ctx:null,data:empty(),directorData:null,faceData:null,overviewPay:null,overviewPayBusy:false,overviewPayError:"",v5Metric:"hours",v5Span:"month",v5Date:"",v5TeamMetric:"average",v5TeamSelected:"",
            day:localDay(),month:localDay().slice(0,7),search:"",team:"",filter:"",busy:false,error:"",
            selected:null,selectedDay:"",directorDetail:null,reviewPerson:null,reviewDept:"",source:"saved",note:"",message:"",ref:"",
            requestForm:false,form:{emp:"",day:localDay(),shift:"hanh_chinh",kind:"Nghỉ phép",start:"08:00",end:"17:00",note:""},
            plan:{emp:"",day:localDay(),shift:"hanh_chinh"},
            cameraReady:false,photo:"",faceOp:"verify",faceAction:"in",faceShift:"hanh_chinh",faceEmployee:"",faceSearch:"",faceCode:"",faceResult:"",consent:false,replace:false,
            accountOp:"password",adminPassword:"",password:"",confirmPassword:"",
            chat:[],question:"",chatInfo:null,aiOpen:false,aiTools:true,aiBusy:false,aiInfoBusy:false,aiInfoError:"",aiDay:localDay(),aiMonth:localDay().slice(0,7),noticeItems:[],noticeCount:0,noticeError:"",
        });
        onWillStart(async()=>{try{
            this.state.ctx=await this.get("/dnu/native/session");
            this.state.day=this.state.ctx.today;this.state.month=this.state.day.slice(0,7);
            this.state.form.day=this.state.day;this.state.plan.day=this.state.day;
            if(this.state.page==="payroll"&&!this.state.ctx.payroll&&this.state.ctx.personal)this.state.page="personal";
            await this.reload();
            if(requested==="chat")void this.openAI();
            // The bell uses the same permission-scoped endpoints as the previous portal.
            this.refreshNotices().catch(()=>{});
            this.noticeTimer=setInterval(()=>this.refreshNotices().catch(()=>{}),60000);
        }catch(e){this.state.error=e.message}});
        onWillUnmount(()=>{this.dead=true;if(this.noticeTimer)clearInterval(this.noticeTimer);this.stopCamera()});
    }
    // DNU_EMPLOYEE_V10: display only the employee linked to the active Odoo session.
    get isEmployeeHome(){
        const c=this.c;
        return !!(this.state.ctx&&c.role==="staff"&&!c.admin&&!c.hr&&!c.director&&!c.payroll&&!c.review);
    }
    get employeeHome(){
        const today=this.c.today||this.state.day, month=today.slice(0,7), start=month+"-01";
        const id=Number(this.c.own_id), own=r=>id>0&&Number(r.e)===id;
        const person=dnuList(this.data.people).find(r=>id>0&&Number(r.id)===id);
        const valid=r=>own(r)&&r.d>=start&&r.d<=today&&r.state!=="huy"&&r.state!=="cancelled";
        const rows=dnuList(this.data.rows).filter(valid), confirmed=rows.filter(r=>r.ok);
        const plans=dnuList(this.data.plans).filter(own);
        const todayRows=rows.filter(r=>r.d===today);
        const todayPlans=plans.filter(r=>r.d===today);
        const requests=dnuList(this.data.tickets).filter(own);
        const pending=requests.filter(r=>r.state==="Chờ duyệt").length;
        const hours=dnuSum(confirmed,r=>r.h), credits=dnuSum(confirmed,r=>r.units);
        const late=rows.filter(r=>r.status==="di_muon").length;
        const open=todayRows.some(r=>r.a&&!r.b);
        const recorded=todayRows.some(r=>r.a&&r.b);
        const status=open?"Đang trong ca":recorded?"Đã ghi nhận vào / ra":todayRows.length?"Có bản ghi công":todayPlans.length?"Chưa ghi nhận giờ vào":"Chưa có lịch / bản ghi";
        const week=this.weekDays.map((date,i)=>({date,label:["T2","T3","T4","T5","T6","T7","CN"][i],
            shifts:plans.filter(r=>r.d===date).map(r=>this.shift(r.s)),today:date===today}));
        const days=Array.from({length:Math.min(7,Number(today.slice(-2)))},(_,i)=>{
            const date=addDay(today,i-Math.min(7,Number(today.slice(-2)))+1);
            const a=rows.filter(r=>r.d===date);
            return {date,value:dnuSum(a.filter(r=>r.ok),r=>r.h),records:a.length,draft:a.filter(r=>!r.ok).length};
        });
        const max=Math.max(4,Math.ceil(Math.max(0,...days.map(r=>r.value))/4)*4);
        const selected=days.find(r=>r.date===this.state.emp10Date)||days.at(-1);
        const pay=dnuList(this.state.emp10Pay?.rows).find(r=>r.month===month&&["published","disputed","acknowledged","paid"].includes(r.stage));
        return {today,month,person,todayRows,todayPlans,status,open,recorded,week,days,max,line:dnuV8Line(days,max),selected,pay,
            recent:requests.slice().sort((a,b)=>String(b.d).localeCompare(String(a.d))||number(b.id)-number(a.id)).slice(0,3),
            cards:[
                {label:"Ngày công xác nhận",value:this.fmt(credits),unit:"công",icon:"✓",tone:"green",page:"monthly"},
                {label:"Giờ làm xác nhận",value:this.fmt(hours),unit:"giờ",icon:"◷",tone:"blue",page:"monthly"},
                {label:"Lượt đi muộn",value:this.fmt(late),unit:"lượt",icon:"!",tone:"orange",page:"monthly"},
                {label:"Đơn chờ duyệt",value:this.fmt(pending),unit:"đơn",icon:"✉",tone:"violet",page:"requests"},
            ]};
    }
    async loadEmployeePay(seq){
        if(!this.isEmployeeHome||!this.c.personal||this.dead)return;
        const s=this.state;
        s.emp10PayBusy=true;s.emp10PayError="";
        try{
            const result=await this.get("/fbi/luong-cua-toi/data");
            if(!this.dead&&this.seq===seq&&this.page==="overview"&&this.isEmployeeHome)s.emp10Pay=result;
        }catch(e){
            if(!this.dead&&this.seq===seq&&this.page==="overview")s.emp10PayError=e.message||"Chưa tải được phiếu lương.";
        }finally{
            if(!this.dead&&this.seq===seq&&this.page==="overview")s.emp10PayBusy=false;
        }
    }
    async employeeAttendance(action){
        if(!this.c.face||this.state.busy||!this.isEmployeeHome)return;
        const home=this.employeeHome;
        const active=home.todayRows.find(r=>r.a&&!r.b);
        await this.go("camera");
        if(this.page!=="camera"||this.state.error)return;
        this.state.faceAction=action;
        if(action==="out"&&active&&this.shifts.some(s=>s[0]===active.s))this.state.faceShift=active.s;
    }
    async employeeRequest(){
        if(this.state.busy||!this.c.own_id)return;
        await this.go("requests");
        if(this.page==="requests"&&!this.state.error)this.startRequest();
    }
    get c(){return this.state.ctx||{}}
    get data(){return this.state.data||{}}
    get page(){return this.state.page}
    get nav(){return Object.keys(PAGES).filter(p=>this.allowed(p)).map(p=>({id:p,label:PAGES[p][0],icon:PAGES[p][1]}))}
    allowed(p){
        if(!this.state.ctx)return p==="overview";
        if(p==="hr")return this.c.hr;
        if(p==="accounts"||p==="history")return this.c.admin;
        if(p==="camera")return this.c.face;
        if(p==="personal")return this.c.personal;
        if(p==="payroll")return this.c.payroll;
        if(p==="review")return this.c.review;
        if(p==="director"||p==="insights")return this.c.director;
        return true;
    }
    async fetchJson(path,opts={}){
        const r=await fetch(path,{credentials:"same-origin",cache:"no-store",...opts});
        const ct=r.headers.get("content-type")||"";
        if(!ct.includes("json"))throw Error(r.status===403?"Tài khoản không có quyền.":"Không nhận được dữ liệu Odoo. Kiểm tra đăng nhập hoặc nhật ký máy chủ.");
        const v=await r.json();
        if(!r.ok||v.error)throw Error(v.error||"Odoo chưa thực hiện thành công.");
        return v;
    }
    get(path,params={}){const q=new URLSearchParams(Object.entries(params).filter(([,v])=>v!==null&&v!==undefined));return this.fetchJson(path+(q.toString()?"?"+q:""))}
    post(path,params={}){
        const body=new URLSearchParams({csrf_token:this.c.csrf});
        for(const [k,v] of Object.entries(params))body.set(k,String(v??""));
        return this.fetchJson(path,{method:"POST",headers:{"Content-Type":"application/x-www-form-urlencoded"},body});
    }
    async go(page){
        if(!this.allowed(page)){this.toast("Bạn không có quyền truy cập chức năng này.","warning");return}
        if(page==="chat")return this.openAI();
        if(page==="hr")return this.openNative("nhan_su.action_nhan_vien");
        this.stopCamera();
        this.state.emp10Pay=null;this.state.emp10PayBusy=false;this.state.emp10PayError="";this.state.emp10ShowPay=false;this.state.emp10Date="";
        this.state.data=empty();this.state.directorData=null;this.state.overviewPay=null;this.state.overviewPayBusy=false;this.state.overviewPayError="";
        this.state.v5Metric="hours";this.state.v5Date="";this.state.v5TeamSelected="";this.state.page=page;this.state.search="";this.state.team="";this.state.filter="";
        this.state.selected=null;this.state.selectedDay="";this.state.directorDetail=null;this.state.faceResult="";this.state.reviewPerson=null;this.state.reviewDept="";
        this.state.note="";this.state.message="";this.state.ref="";this.state.error="";
        await this.reload();
    }
    openNative(xmlid){return this.action.doAction(xmlid)}
    async reload(){
        if(!this.state.ctx)return;
        const seq=++this.seq,p=this.page,s=this.state;
        s.busy=true;s.error="";
        if(p==="overview"&&this.isEmployeeHome){s.day=this.c.today||s.day;s.month=s.day.slice(0,7);s.emp10Pay=null;s.emp10PayBusy=false;s.emp10PayError="";s.emp10ShowPay=false;}
        if(p==="overview"){s.overviewPay=null;s.overviewPayBusy=false;s.overviewPayError="";}
        try{
            let v=empty(),director=null;
            if(!this.allowed(p))throw Error("Tài khoản không có quyền xem chức năng này.");
            if(["overview","attendance","monthly","schedule","requests"].includes(p)){
                v=await this.post("/cham-cong/api",{op:"load",day:s.day});
                if(p==="overview"&&this.c.director)director=await this.get("/dnu/director/overview/data",{month:s.month});
            }else if(p==="payroll")v=await this.get("/fbi/quy-trinh-luong/data",{month:s.month});
            else if(p==="personal")v=await this.get("/fbi/luong-cua-toi/data");
            else if(p==="review")v=await this.get("/dnu/attendance-review/data",{month:s.month,dept:s.reviewDept,source:s.source});
            else if(p==="director")v=await this.get("/dnu/director/overview/data",{month:s.month});
            else if(p==="insights")v=await this.get("/dnu/director/insights/data",{month:s.month});
            else if(p==="camera")v=await this.get("/dnu/native/face-context");
            else if(p==="accounts")v=await this.post("/cham-cong/accounts/api",{op:"load"});
            else if(p==="history")v=await this.get("/cham-cong/face-history/data",{day:s.day});
            else if(p==="chat"){v=await this.get("/fbi/gemini/info")}
            else if(p==="notifications"){await this.refreshNotices();v={}}
            if(seq!==this.seq||this.dead)return;
            s.data=v;s.directorData=director;
            if(p==="overview"&&this.isEmployeeHome&&this.c.personal){void this.loadEmployeePay(seq);}
            if(p==="overview"&&!this.c.director&&this.c.payroll){void this.loadOverviewPay(seq,s.day.slice(0,7));}
            if(p==="review"&&v.selected)s.reviewDept=String(v.departments.find(d=>d.name===v.selected.data.department)?.id??s.reviewDept);
            if(p==="camera"){
                s.faceShift=v.shift||"hanh_chinh";
                if(!v.self)s.faceOp="enroll";
                else if(!v.registered)s.faceOp="enroll_self";
                else s.faceOp="verify";
            }
            if(p==="chat")s.chatInfo=v;
            if(s.selected&&!["review","camera"].includes(p)&&!(v.rows||v.roster||[]).some(x=>x.id===s.selected))s.selected=null;
        }catch(e){if(seq===this.seq&&!this.dead){s.error=e.message;s.data=empty();s.directorData=null}}
        finally{if(seq===this.seq&&!this.dead)s.busy=false}
    }
    toast(msg,type="success"){this.notification.add(msg,{type})}
    async mutate(path,params,question,refresh=true){
        if(this.state.busy)return;
        if(question&&!window.confirm(question))return;
        this.state.busy=true;this.state.error="";
        try{
            const v=await this.post(path,params);
            if(!v.ok)throw Error(v.error||"Thao tác chưa hoàn tất.");
            this.toast(v.message||"Đã lưu thành công.");
            if(refresh)await this.reload();
            this.refreshNotices().catch(()=>{});
            return v;
        }catch(e){this.state.error=e.message;this.toast(e.message,"danger")}
        finally{this.state.busy=false}
    }
    str(v){return String(v)}
    teamPct(t){return Math.min(100,number(t.active)/Math.max(1,number(this.executive?.people))*100)}
    setToday(){this.state.day=this.c.today;return this.reload()}
    changeMonth(){this.state.selected=null;this.state.directorDetail=null;this.state.reviewDept="";this.state.reviewPerson=null;return this.reload()}
    closeDetail(){this.state.selected=null;this.state.selectedDay="";this.state.directorDetail=null;this.state.adminPassword="";this.state.password="";this.state.confirmPassword=""}
    closeRequest(){this.state.requestForm=false}
    newChat(){if(this.state.aiBusy)return;this.state.chat=[];this.state.question="";this.scrollAI();}
    printPage(){window.print()}
    faceSelectionChanged(){this.stopCamera();this.state.consent=false;this.state.replace=false;this.state.faceResult=""}
    detailScroll(){requestAnimationFrame(()=>requestAnimationFrame(()=>{if(!this.dead)document.querySelector(".dnu-native .dnu-n-detail")?.scrollIntoView({block:"start",behavior:"smooth"})}))}
    fmt(v){return v===undefined||v===null?"—":number(v).toLocaleString("vi-VN",{maximumFractionDigits:2})}
    cash(v){return v===undefined||v===null?"—":Math.round(number(v)).toLocaleString("vi-VN")+" đ"}
    date(v){return splitDate(v)}
    shift(v){return SHIFTS.find(a=>a[0]===v)?.[1]||v||"—"}
    status(v){return STATUS[v]||v||"—"}
    stage(v){return STAGES[v]||v||"—"}
    reviewState(v){return REVIEW[v]||v||"—"}
    stageColor(v){return ["paid","acknowledged","approved"].includes(v)?"good":v==="disputed"?"bad":["waiting","draft"].includes(v)?"warn":"neutral"}
    person(id){return (this.data.people||[]).find(p=>p.id===id)||{}}
    match(...v){return norm(v.join(" ")).includes(norm(this.state.search))}
    personMatch(p){return this.match(p.name,p.code,p.team,p.department,p.dept)&&(!this.state.team||this.state.team===(p.team||p.department||p.dept))}
    get teams(){const rows=[this.data.people,this.data.rows,this.data.roster,this.data.employees].find(Array.isArray)||[];return [...new Set(rows.map(x=>x.team||x.department||x.dept).filter(Boolean))].sort()}
    get todayRows(){return (this.data.rows||[]).filter(r=>r.d===this.state.day)}
    get attendanceRows(){return this.attendanceScopeRows.filter(r=>this.attendanceMatches(r,this.state.filter))}
    navGlyph(id){
        return ({overview:"⌂",attendance:"▦",schedule:"▤",monthly:"▥",requests:"✉",camera:"◎",hr:"♙",accounts:"⚿",history:"◷",review:"✓",payroll:"₫",personal:"≡",director:"◈",insights:"↗",notifications:"◉",chat:"✦"})[id]||"·";
    }
    get v5Admin(){return v5Admin(this.data,this.state.day,this.c.today||this.state.day,p=>this.personMatch(p))}
    get v5Director(){return v5Director(this.executive)}
    get v5Trend(){
        const days=this.c.director?this.v5Director.days:this.v5Admin.days;
        const modes=this.c.director?[["hours","Giờ xác nhận"],["credit","Ngày công"],["records","Bản ghi"],["draft","Ca nháp"]]:[["hours","Giờ xác nhận"],["people","Lượt người vào ca"],["late","Lượt đi muộn"],["draft","Ca nháp"]];
        const mode=modes.some(x=>x[0]===this.state.v5Metric)?this.state.v5Metric:"hours";
        const trend=v5Trend(days,mode,this.state.v5Span);
        return {...trend,line:dnuV8Line(trend.days,trend.max),modes,mode,label:modes.find(x=>x[0]===mode)[1],
            selected:trend.days.find(d=>d.date===this.state.v5Date)||trend.maxDay&&trend.days.find(d=>d.date===trend.maxDay.date)||trend.days.at(-1)||null};
    }
    get v5Teams(){
        const base=this.c.director?this.v5Director.teams:this.v5Admin.teams;
        const options=this.c.director?[["average","Giờ/người có giờ"],["hours","Tổng giờ"],["active","Nhân sự"],["missing","Ca thiếu"],["late","Lượt muộn"]]:[["average","Giờ/người có công"],["hours","Tổng giờ"],["active","Nhân sự"],["late","Lượt muộn"],["rate","% xác nhận"]];
        const mode=options.some(x=>x[0]===this.state.v5TeamMetric)?this.state.v5TeamMetric:"average";
        const sorted=base.filter(t=>mode!=="average"||t.worked>0).filter(t=>mode!=="rate"||t.records>0).map(t=>({...t,value:dnuNum(t[mode])})).sort((x,y)=>y.value-x.value||String(x.label).localeCompare(String(y.label),"vi"));
        const rows=dnuRank(sorted);
        if(mode==="rate")for(const r of rows)r.pct=Math.min(100,r.value);
        return {rows,options,mode,label:options.find(x=>x[0]===mode)[1]};
    }
    get v5Compare(){return v5Comparison(this.data)}
    get v5Pay(){return v5Payroll(this.data,p=>this.personMatch(p))}
    v5Percent(a,b){return b?this.fmt(v5Round(v5Pct(a,b)))+"%":"—"}
    v5Change(n){return n===null?"Không có nền so sánh":(n>0?"+":"")+this.fmt(v5Round(n))+"%"}
    async v5OpenDay(date){
        if(!date||!this.allowed("attendance"))return;
        const search=this.state.search,team=this.state.team;
        this.state.day=date;await this.go("attendance");
        if(this.page==="attendance"){this.state.search=search;this.state.team=team;}
    }
    v5TeamSelect(label){
        this.state.v5TeamSelected=this.state.v5TeamSelected===label?"":label;
    }
    get v5SelectedTeam(){return this.v5Teams.rows.find(r=>r.label===this.state.v5TeamSelected)||null}
    v5PayFilter(key){this.state.filter=this.state.filter===key?"":key;}
    get v5AdminHeadcount(){return v5Ring(this.v5Admin.department)}
    get v5DirectorConfirmPct(){const x=this.v5Director;return v5Pct(x.confirmed,x.confirmed+x.draft)}

    get overviewAnalytics(){return dnuAttendance(this.data,this.state.day,this.c.today||this.state.day,p=>this.personMatch(p))}
    get overviewPayAnalytics(){return this.state.overviewPay ? dnuPayAnalytics(this.state.overviewPay,p=>this.personMatch(p)) : null}
    get payrollAnalytics(){return dnuPayAnalytics(this.data,p=>this.personMatch(p))}
    get directorAnalytics(){
        const d=this.executive||{}, a=d.attendance||{}, pay=d.payroll||{};
        return {
            donut:dnuDonut(dnuNum(a.confirmed),dnuNum(a.draft)),
            teams:dnuRank(dnuList(d.teams).map(t=>({label:t.name,value:dnuNum(t.confirmed_hours)})).sort((x,y)=>y.value-x.value)),
            payroll:dnuRank(Object.entries(pay.stages||{}).map(([key,value])=>({label:STAGES[key]||key,value:dnuNum(value)})).filter(x=>x.value>0)),
            issues:dnuRank([{label:"Thiếu công (ca đã qua)",value:dnuNum(a.missing),color:"#db5274"},{label:"Đi muộn",value:dnuNum(a.late),color:"#f59e0b"},{label:"Ca nháp",value:dnuNum(a.draft),color:"#7c3aed"}]),
            signedMoney:dnuNum(pay.signed_unpaid),paidMoney:dnuNum(pay.paid),waitingMoney:dnuNum(pay.waiting_total),
        };
    }
    openOverviewPayroll(){this.state.month=this.state.day.slice(0,7);return this.go("payroll")}
    async loadOverviewPay(seq,month){
        if(!this.c.payroll||this.c.director||this.dead)return;
        this.state.overviewPayBusy=true;
        this.state.overviewPayError="";
        try{
            const result=await this.get("/fbi/quy-trinh-luong/data",{month});
            if(!this.dead&&this.seq===seq&&this.page==="overview")this.state.overviewPay=result;
        }catch(e){
            if(!this.dead&&this.seq===seq&&this.page==="overview")this.state.overviewPayError=e.message||"Chưa tải được thống kê lương.";
        }finally{
            if(!this.dead&&this.seq===seq&&this.page==="overview")this.state.overviewPayBusy=false;
        }
    }

    get overviewKpis(){const rows=this.todayRows;return [
        {label:"Đã vào ca",value:new Set(rows.filter(r=>r.a).map(r=>r.e)).size,icon:"fa-sign-in",tone:"blue"},
        {label:"Đang làm",value:new Set(rows.filter(r=>r.a&&!r.b).map(r=>r.e)).size,icon:"fa-clock-o",tone:"green"},
        {label:"Đi muộn",value:rows.filter(r=>r.status==="di_muon").length,icon:"fa-exclamation-circle",tone:"orange"},
        {label:"Đơn cần duyệt",value:(this.data.tickets||[]).filter(r=>r.can_review).length,icon:"fa-file-text-o",tone:"violet"},
    ]}
    get weekly(){const end=this.state.day;const values=Array.from({length:7},(_,i)=>{const day=addDay(end,i-6);return {day,value:(this.data.rows||[]).filter(r=>r.d===day).reduce((a,r)=>a+number(r.h),0)}});
        const max=Math.max(1,...values.map(x=>x.value));return values.map(x=>({...x,height:Math.max(1,x.value/max*100)}))}
    get monthPeople(){return (this.data.people||[]).filter(p=>this.personMatch(p)).map(p=>{
        const a=(this.data.rows||[]).filter(r=>r.e===p.id&&r.d.startsWith(this.state.day.slice(0,7)));
        return {...p,hours:a.filter(r=>r.ok).reduce((s,r)=>s+number(r.h),0),credit:a.filter(r=>r.ok).reduce((s,r)=>s+number(r.units),0),draft:a.filter(r=>!r.ok).length,late:a.filter(r=>r.status==="di_muon").length};
    })}
    get weekDays(){let start=this.data.week||this.state.day;return Array.from({length:7},(_,i)=>addDay(start,i))}
    // DNU_WORKFORCE_V6: UI helpers; existing Odoo endpoints retain all authorization.
    get scheduleGrid(){
        const dates=this.weekDays,slots=new Map(),locked=new Set();
        for(const r of dnuList(this.data.plans)){
            const key=r.e+"|"+r.d;
            if(!slots.has(key))slots.set(key,[]);
            slots.get(key).push(r);
        }
        for(const r of dnuList(this.data.rows))locked.add(r.e+"|"+r.d);
        const permitted=new Set(this.planPeople.map(p=>p.id));
        const today=this.data.today||this.c.today;
        return this.schedulePeople.map(p=>({...p,cells:dates.map(day=>{
            const k=p.id+"|"+day,plans=slots.get(k)||[],current=plans[0]?.s||"";
            let reason="";
            if(!today||day<today)reason="Ngày đã qua";
            else if(!p.active)reason="Nhân viên không hoạt động";
            else if(!permitted.has(p.id))reason="Chỉ được xem";
            else if(locked.has(k))reason="Đã có bản ghi công";
            else if(plans.length>1)reason="Có nhiều lịch, cần đối soát";
            else if(current&&!SHIFTS.some(s=>s[0]===current))reason="Ca không thuộc danh mục";
            return {day,current,reason,editable:!reason};
        })}));
    }
    get scheduleWeekStats(){
        const g=this.scheduleGrid;
        const cells=g.flatMap(p=>p.cells);
        return {people:g.length,assigned:cells.filter(x=>x.current).length,editable:cells.filter(x=>x.editable).length,
            unassigned:cells.filter(x=>x.editable&&!x.current).length};
    }
    async changeScheduleCell(id,day,ev){
        const input=ev.currentTarget||ev.target;
        const next=String(input?.value??"");
        const p=this.scheduleGrid.find(r=>r.id===id),cell=p?.cells.find(x=>x.day===day);
        // Revert immediately: the selector only shows a new value once the server reloads it.
        if(input)input.value=cell?.current||"";
        if(this.page!=="schedule"||!cell?.editable||this.state.busy)return;
        if(next===cell.current||next&&!SHIFTS.some(x=>x[0]===next))return;
        if(!next&&!cell.current)return;
        const shift=next||cell.current;
        const question=cell.current?(!next?"Bỏ phân ca "+p.name+" ngày "+this.date(day)+"?":
            "Đổi ca "+p.name+" ngày "+this.date(day)+" sang "+this.shift(next)+"?"):"";
        await this.mutate("/cham-cong/api",{op:next?"plan":"clear",emp:String(id),day,shift},question);
    }
    attendanceMatches(r,filter){
        if(!filter)return true;
        if(filter==="pending_confirm")return !r.ok&&!!r.a&&!!r.b;
        if(filter==="open_shift")return !!r.a&&!r.b;
        if(filter==="unconfirmed")return !r.ok;
        if(filter==="confirmed")return !!r.ok;
        if(filter==="exceptions")return ["di_muon","thieu_cong","ve_som"].includes(r.status)||!!r.a&&!r.b||!r.ok;
        return r.status===filter;
    }
    get attendanceScopeRows(){return this.todayRows.filter(r=>this.personMatch(this.person(r.e)))}
    get attendanceQuick(){
        const all=this.attendanceScopeRows;
        return [
            {key:"",label:"Tổng bản ghi",value:all.length,tone:"blue"},
            {key:"confirmed",label:"Đã xác nhận",value:all.filter(r=>r.ok).length,tone:"green"},
            {key:"pending_confirm",label:"Đủ giờ vào/ra, chưa xác nhận",value:all.filter(r=>this.attendanceMatches(r,"pending_confirm")).length,tone:"violet"},
            {key:"di_muon",label:"Đi muộn",value:all.filter(r=>r.status==="di_muon").length,tone:"orange"},
            {key:"open_shift",label:"Có giờ vào, chưa ra",value:all.filter(r=>this.attendanceMatches(r,"open_shift")).length,tone:"orange"},
            {key:"exceptions",label:"Cần kiểm tra",value:all.filter(r=>this.attendanceMatches(r,"exceptions")).length,tone:"rose"},
        ];
    }
    get missingPlanRows(){
        const planned=dnuList(this.data.plans).filter(r=>r.d===this.state.day&&this.personMatch(this.person(r.e)));
        const seen=new Set(this.todayRows.map(r=>r.e+"|"+r.s));
        const unique=new Map();
        for(const r of planned){const key=r.e+"|"+r.s;if(!seen.has(key))unique.set(key,r)}
        return [...unique.values()];
    }
    setQuickFilter(key){this.state.filter=this.state.filter===key?"":key}
    payMatches(r,filter){
        if(!filter)return true;
        if(filter==="issue")return !!(r.stored?.dnu_issue||r.stored?.stage==="disputed");
        if(filter==="review")return !!r.review;
        return (r.stored?.stage||"none")===filter;
    }
    get payrollQuick(){
        const rows=dnuList(this.data.rows).filter(r=>this.personMatch(r));
        return [
            ["none","Chưa lập phiếu","blue"],["review","Cần đối soát","orange"],["issue","Thắc mắc / rà soát","rose"],
            ["waiting","Chờ Giám đốc ký","violet"],["approved","Đã ký, chưa gửi","blue"],["acknowledged","Đã đối chiếu","green"],["paid","Đã ghi nhận phát","green"]
        ].map(([key,label,tone])=>({key,label,tone,value:rows.filter(r=>this.payMatches(r,key)).length}));
    }
    async openAI(){
        if(!this.state.ctx)return;
        const s=this.state;
        if(!s.aiOpen){
            s.aiOpen=true;
            s.aiDay=s.day||this.c.today;
            s.aiMonth=(["payroll","review","director","insights"].includes(this.page)?s.month:s.day?.slice(0,7))||this.c.today.slice(0,7);
        }
        if(!s.chatInfo&&!s.aiInfoBusy)await this.loadAIInfo();
        this.scrollAI();
    }
    closeAI(){this.state.aiOpen=false}
    async loadAIInfo(){
        const s=this.state;if(!s.ctx||s.aiInfoBusy)return;
        s.aiInfoBusy=true;s.aiInfoError="";
        try{const info=await this.get("/fbi/gemini/info");if(!this.dead)s.chatInfo=info}
        catch(e){if(!this.dead)s.aiInfoError=e.message||"Chưa tải được trạng thái Gemini."}
        finally{if(!this.dead)s.aiInfoBusy=false}
    }
    scrollAI(){
        requestAnimationFrame(()=>requestAnimationFrame(()=>{
            if(!this.dead&&this.state.aiOpen){
                const el=document.querySelector(".dnu-native .dnu-v6-ai-body");
                if(el)el.scrollTop=el.scrollHeight;
            }
        }));
    }
    aiKey(ev){
        if(ev.key==="Enter"&&!ev.shiftKey&&!ev.isComposing){ev.preventDefault();void this.ask();}
        if(ev.key==="Escape")this.closeAI();
    }
    get aiReports(){
        const options=[["day","Chấm công ngày"],["month","Đối soát công tháng"],["schedule","Lịch ca tuần"]];
        if(this.c.payroll)options.push(["payroll","Tiến độ bảng lương"]);
        if(this.c.personal)options.push(["personal","Lương của tôi"]);
        return options;
    }
    async aiNavigate(page,filter=""){
        if(!this.allowed(page))return;
        const s=this.state;
        if(["attendance","monthly","schedule"].includes(page)&&s.aiDay)s.day=s.aiDay;
        if(page==="payroll"&&s.aiMonth)s.month=s.aiMonth;
        this.closeAI();await this.go(page);
        if(this.page===page&&filter)s.filter=filter;
    }
    // DNU_SMART_AI_V7: only unambiguous, whole-scope report requests use the
    // existing authorized local API. Everything else is interpreted by Gemini.
    naturalReport(question){
        const s=this.state,c=this.c,today=c.today;
        if(!/^\d{4}-\d{2}-\d{2}$/.test(today||""))return null;
        const q=String(question).normalize("NFD").replace(/[\u0300-\u036f]/g,"").replace(/đ/gi,"d").toLowerCase()
            .replace(/^[\s,]+|[\s?!.,]+$/g,"").replace(/\s+/g," ")
            .replace(/^(?:dnu ai[, ]+|cho (?:toi|minh|em) (?:xem|biet) |hay |ban (?:cho (?:toi|minh|em) |co the )?(?:xem|thong ke|bao cao) )/,"")
            .replace(/(?: nhe| voi| a| di)$/,"");
        const monthOf=(offset)=>{
            const [y,m]=today.slice(0,7).split("-").map(Number);
            const d=new Date(Date.UTC(y,m-1+offset,1));
            return d.toISOString().slice(0,7);
        };
        const mk=(key,day=today,month=day.slice(0,7),metric="")=>({key,day,month,metric,question});
        let m=q.match(/^(?:(?:tong hop|thong ke|bao cao|tinh hinh|kiem tra) )?(?:cham cong|bang cong)(?: (hom nay|hom qua))?$/);
        if(m)return mk("day",m[1]==="hom qua"?addDay(today,-1):today);
        m=q.match(/^(?:tong hop|thong ke|bao cao|doi soat|tinh hinh) (?:cong|cham cong|bang cong) (thang nay|thang truoc)$/);
        if(m){
            const month=monthOf(m[1]==="thang truoc"?-1:0);
            const day=m[1]==="thang truoc"?addDay(today.slice(0,7)+"-01",-1):today;
            return mk("month",day,month);
        }
        m=q.match(/^(?:(?:tong hop|thong ke|bao cao) )?(?:lich ca|lich phan ca) (tuan nay|tuan truoc|tuan sau)$/);
        if(m)return mk("schedule",addDay(today,m[1]==="tuan truoc"?-7:m[1]==="tuan sau"?7:0));
        // These routes understand actual V6 payroll stages; company permission
        // is required, and each request still reaches the protected Odoo endpoint.
        if(!c.payroll)return null;
        m=q.match(/^(?:tien do|tinh hinh|thong ke|tong hop|bao cao) (?:bang luong|duyet luong|quy trinh luong)(?: (thang nay|thang truoc))?$/);
        if(m)return mk("payroll",today,monthOf(m[1]==="thang truoc"?-1:0));
        const statusPattern="(?:phieu luong|phieu|bang luong)";
        const stages=[
            ["waiting","(?:dang )?cho (?:giam doc|sep) (?:ky|duyet)"],
            ["issue","(?:dang )?(?:co thac mac|can ra soat)"],
            ["paid","(?:da )?(?:ghi nhan phat|thanh toan)"]
        ];
        for(const [metric,stage] of stages){
            const pattern=new RegExp("^(?:(thang nay|thang truoc) )?(?:co )?bao nhieu "+statusPattern+" "+stage+"(?: (thang nay|thang truoc))?$");
            m=q.match(pattern);
            if(m&&!(m[1]&&m[2]))return mk("payroll",today,monthOf((m[1]||m[2])==="thang truoc"?-1:0),metric);
        }
        return null;
    }
    async runAIReport(key,opts={}){
        const s=this.state,pick=this.aiReports.find(x=>x[0]===key);
        if(!s.ctx||s.aiBusy||!pick)return;
        const day=opts.day||s.aiDay,month=opts.month||s.aiMonth;
        if(["day","month","schedule"].includes(key)&&!/^\d{4}-\d{2}-\d{2}$/.test(day)){this.toast("Chọn ngày báo cáo hợp lệ.","warning");return}
        if(["payroll","personal"].includes(key)&&!/^\d{4}-\d{2}$/.test(month)){this.toast("Chọn kỳ lương hợp lệ.","warning");return}
        if(["day","month"].includes(key)&&day>this.c.today){this.toast("Ngày báo cáo công không được ở tương lai.","warning");return}
        const label=pick[1]+" · "+(["payroll","personal"].includes(key)?month:this.date(day));
        s.chat.push({role:"user",text:opts.question||label,local:true,typed:!!opts.question});s.question="";s.aiBusy=true;this.scrollAI();
        try{
            let answer="";
            if(["day","month","schedule"].includes(key)){
                const data=await this.post("/cham-cong/api",{op:"load",day});
                const rows=dnuList(data.rows),plans=dnuList(data.plans),people=dnuList(data.people);
                if(!Array.isArray(data.rows)||!Array.isArray(data.people))throw Error("Odoo chưa trả dữ liệu chấm công hợp lệ.");
                if(key==="day"){
                    const records=rows.filter(r=>r.d===day),daily=plans.filter(r=>r.d===day);
                    const seen=new Set(records.map(r=>r.e+"|"+r.s));
                    const missing=new Set(daily.filter(r=>!seen.has(r.e+"|"+r.s)).map(r=>r.e+"|"+r.s)).size;
                    answer="BẢNG CÔNG "+this.date(day)+"\n"
                        +"• Người đã ghi giờ vào: "+new Set(records.filter(r=>r.a).map(r=>r.e)).size+"\n"
                        +"• Có giờ vào chưa ra: "+records.filter(r=>r.a&&!r.b).length+" bản ghi\n"
                        +"• Đi muộn: "+records.filter(r=>r.status==="di_muon").length+" lượt\n"
                        +"• Đã xác nhận: "+records.filter(r=>r.ok).length+" / "+records.length+" bản ghi\n"
                        +"• Ca đã phân chưa có bản ghi cùng ca: "+missing+"\n"
                        +"• Giờ đã xác nhận: "+this.fmt(dnuSum(records.filter(r=>r.ok),r=>r.h))+" giờ\n"
                        +"Chưa có bản ghi không đồng nghĩa với vắng mặt.";
                }else if(key==="month"){
                    const from=day.slice(0,7)+"-01",period=rows.filter(r=>r.d>=from&&r.d<=day);
                    const confirmed=period.filter(r=>r.ok);
                    answer="ĐỐI SOÁT CÔNG "+this.date(from)+" – "+this.date(day)+"\n"
                        +"• Công xác nhận: "+this.fmt(dnuSum(confirmed,r=>r.units))+"\n"
                        +"• Giờ xác nhận: "+this.fmt(dnuSum(confirmed,r=>r.h))+"\n"
                        +"• Ca chưa xác nhận: "+period.filter(r=>!r.ok).length+"\n"
                        +"• Đi muộn: "+period.filter(r=>r.status==="di_muon").length+" lượt\n"
                        +"• Ca có giờ vào chưa ra (trước hôm nay): "+period.filter(r=>r.a&&!r.b&&r.d<this.c.today).length+"\n"
                        +"• Bản ghi có trạng thái thiếu công: "+period.filter(r=>r.status==="thieu_cong").length+"\n"
                        +"Đây là thống kê bản ghi, không tự chốt lương.";
                }else{
                    const week=data.week||day,counts=new Map();
                    for(const r of plans)counts.set(r.s,(counts.get(r.s)||0)+1);
                    answer="LỊCH CA TUẦN "+this.date(week)+" – "+this.date(addDay(week,6))+"\n"
                        +"• Số nhân viên có lịch: "+new Set(plans.map(r=>r.e)).size+" / "+people.length+" hồ sơ trong phạm vi\n"
                        +"• Tổng ca đã phân: "+plans.length+"\n"
                        +[...counts].map(([shift,count])=>"• "+this.shift(shift)+": "+count+" ca").join("\n");
                }
            }else if(key==="payroll"){
                if(!this.c.payroll)throw Error("Bạn không có quyền xem bảng lương doanh nghiệp.");
                const data=await this.get("/fbi/quy-trinh-luong/data",{month});
                if(!Array.isArray(data.rows))throw Error("Odoo chưa trả dữ liệu lương hợp lệ.");
                const all=data.rows,valid=all.filter(r=>r.stored&&r.stored.stage!=="cancelled");
                const approved=valid.filter(r=>["approved","published","disputed","acknowledged","paid"].includes(r.stored.stage));
                answer="TIẾN ĐỘ BẢNG LƯƠNG "+month+"\n"
                    +"• Phiếu lưu: "+valid.length+" / "+all.length+" nhân viên\n"
                    +"• Cần đối soát: "+all.filter(r=>r.review).length+"\n"
                    +"• Chờ Giám đốc ký: "+valid.filter(r=>r.stored.stage==="waiting").length+"\n"
                    +"• Có thắc mắc / rà soát: "+all.filter(r=>this.payMatches(r,"issue")).length+"\n"
                    +"• Thực lĩnh đã ký / đã ghi nhận phát: "+this.cash(approved.reduce((n,r)=>n+number(r.stored.thuc_linh),0))+"\n"
                    +"• Đã ghi nhận phát: "+valid.filter(r=>r.stored.stage==="paid").length+" phiếu";
                if(opts.metric){
                    const metrics={
                        waiting:["Phiếu chờ Giám đốc ký",valid.filter(r=>r.stored.stage==="waiting").length],
                        issue:["Phiếu cần rà soát / có thắc mắc",all.filter(r=>this.payMatches(r,"issue")).length],
                        paid:["Phiếu đã ghi nhận phát",valid.filter(r=>r.stored.stage==="paid").length]
                    };
                    const result=metrics[opts.metric];
                    if(result)answer=result[0]+" trong kỳ "+month+": "+this.fmt(result[1])+".\n\n"+answer;
                }
                if(data.coursework_cutoff)answer+="\nKỳ kiểm thử · đến "+this.date(data.coursework_cutoff)+", không thanh toán thực tế.";
            }else if(key==="personal"){
                if(!this.c.personal)throw Error("Bạn không có quyền xem phiếu lương cá nhân.");
                const data=await this.get("/fbi/luong-cua-toi/data");
                if(!Array.isArray(data.rows))throw Error("Odoo chưa trả dữ liệu lương hợp lệ.");
                const rows=data.rows.filter(r=>r.month===month);
                answer="LƯƠNG CỦA TÔI "+month+"\n";
                if(!rows.length)answer+="Chưa có phiếu lương đã gửi hoặc đã phát trong kỳ.";
                else if(rows.length!==1)answer+="Có nhiều phiếu trong kỳ. Mở Lương của tôi để kiểm tra từng phiếu.";
                else{const r=rows[0];answer+="• Thực lĩnh: "+this.cash(r.amounts?.thuc_linh)+"\n• Trạng thái: "+(STAGES[r.stage]||r.stage||"—");if(r.coursework_cutoff)answer+="\nKỳ kiểm thử · không thanh toán.";}
            }
            if(!this.dead)s.chat.push({role:"ai",text:answer+"\n\nPhạm vi tài khoản hiện tại; không áp dụng bộ lọc của trang.",source:"Báo cáo trực tiếp từ Odoo · chỉ đọc, không gửi số liệu sang Gemini",local:true});
        }catch(e){if(!this.dead)s.chat.push({role:"ai",text:e.message||"Không tải được báo cáo.",error:true,local:true})}
        finally{if(!this.dead){s.aiBusy=false;this.scrollAI();}}
    }

    get schedulePeople(){return (this.data.people||[]).filter(p=>this.personMatch(p))}
    get canPlan(){return !!(this.data.can_plan||this.data.manager||this.data.department_head||this.data.is_department_head)}
    get planPeople(){return (this.data.people||[]).filter(p=>this.data.dnu_org?p.can_plan:(this.data.manager||(!p.me&&(this.data.department_head||this.data.is_department_head))))}
    planAt(id,day){return (this.data.plans||[]).find(p=>p.e===id&&p.d===day)}
    async planSave(op){const p=this.state.plan;if(!p.emp){this.toast("Chọn nhân viên.","warning");return}await this.mutate("/cham-cong/api",{...p,op},op==="clear"?"Xóa ca đã phân ngày này?":"Lưu lịch phân ca?")}
    editPlan(p,day){this.state.plan.emp=String(p.id);this.state.plan.day=day;this.state.plan.shift=this.planAt(p.id,day)?.s||"hanh_chinh"}
    weekMove(n){this.state.day=addDay(this.state.day,n*7);this.reload()}
    get tickets(){return (this.data.tickets||[]).filter(r=>this.personMatch({...this.person(r.e),name:r.employee_name||this.person(r.e).name,team:r.team||this.person(r.e).team})&&(!this.state.filter||r.state===this.state.filter)).sort((a,b)=>Number(b.can_review)-Number(a.can_review))}
    startRequest(){const p=(this.data.people||[]).find(p=>p.me);if(!p){this.toast("Tài khoản chưa liên kết hồ sơ.","warning");return}
        this.state.form={emp:String(p.id),day:this.state.day,shift:this.planAt(p.id,this.state.day)?.s||"hanh_chinh",kind:"Nghỉ phép",start:"08:00",end:"17:00",note:""};this.state.requestForm=true}
    async sendRequest(){const f=this.state.form;if(!f.note.trim()){this.toast("Nhập lý do.","warning");return}
        const v=await this.mutate("/cham-cong/api",{...f,op:"ask"},"Gửi đơn theo quy trình phê duyệt?");if(v)this.state.requestForm=false}
    decide(r,op){return this.mutate("/cham-cong/api",{op,id:r.id,emp:r.e,day:r.d,shift:r.s},(op==="approve"?"Duyệt":op==="reject"?"Từ chối":"Xác nhận công")+" của "+(r.employee_name||this.person(r.e).name)+"?")}
    canConfirm(r){return !r.ok&&r.a&&r.b&&(this.data.dnu_org?r.can_confirm:this.data.manager||((this.data.department_head||this.data.is_department_head)&&!this.person(r.e).me))}
    get payrollRows(){return (this.data.rows||[]).filter(p=>this.personMatch(p)&&this.payMatches(p,this.state.filter))
        .sort((a,b)=>Number(!!(b.stored?.dnu_issue||b.stored?.stage==="disputed"))-Number(!!(a.stored?.dnu_issue||a.stored?.stage==="disputed"))||a.name.localeCompare(b.name,"vi"))}
    get payrollStats(){const a=this.data.rows||[];return [
        {label:"Đã lập / Nhân viên",value:a.filter(x=>x.stored).length+" / "+a.length,tone:"blue"},
        {label:"Cần đối soát",value:a.filter(x=>x.review).length,tone:"orange"},
        {label:"Chờ Giám đốc ký",value:a.filter(x=>x.stored?.stage==="waiting").length,tone:"violet"},
        {label:"Thực lĩnh đã duyệt",value:this.cash(a.filter(x=>["approved","published","disputed","acknowledged","paid"].includes(x.stored?.stage)).reduce((s,x)=>s+number(x.stored.thuc_linh),0)),tone:"green"},
    ]}
    get selected(){return (this.data.rows||[]).find(r=>r.id===this.state.selected)||null}
    get selectedStage(){return this.selected?.stored?.stage||"none"}
    select(r){this.state.selected=r.id;this.state.selectedDay="";this.state.message="";this.state.ref=r.stored?.payment_ref||"";this.state.note="";this.state.adminPassword="";this.state.password="";this.state.confirmPassword="";this.detailScroll()}
    get payrollButtons(){const row=this.selected,s=this.selectedStage,A=this.data.role==="accountant",D=this.data.role==="director";if(!row)return [];
        const b=[];
        if(A&&["none","draft"].includes(s))b.push(["calculate_one","Tính phiếu nháp"]);
        if(A&&s==="draft"&&this.data.period_closed&&row.preview)b.push(["submit","Trình Giám đốc"]);
        if(A&&((s==="legacy"&&row.stored?.state==="da_tinh")||s==="cancelled"))b.push(["reopen","Đưa về nháp"]);
        if(A&&s==="approved")b.push(["publish","Gửi nhân viên"]);
        if(A&&s==="disputed")b.push(["reply","Gửi phản hồi"]);
        if(A&&s==="acknowledged")b.push(["paid","Ghi nhận đã phát lương"]);
        if(D&&s==="waiting")b.push(["approve","Ký xác nhận"]);
        if(D&&s==="waiting")b.push(["return","Không duyệt · Trả Kế toán"]);
        if(D&&["approved","published","disputed","acknowledged"].includes(s))b.push(["return","Thu hồi ký · Trả Kế toán"]);
        return b}
    async payrollDo(op,bulk=false){
        const row=bulk?null:this.selected;
        if(op==="reply"&&!this.state.message.trim()){this.toast("Nhập nội dung phản hồi.","warning");return}
        if(op==="paid"&&(!this.state.ref.trim()||(this.data.coursework_cutoff&&!this.state.ref.startsWith("DOAN-")))){this.toast(this.data.coursework_cutoff?"Nhập mã chứng từ kiểm thử bắt đầu bằng DOAN-.":"Nhập mã chứng từ thanh toán.","warning");return}
        await this.mutate("/fbi/quy-trinh-luong/do",{op,month:this.data.month,employee_id:row?.id,payroll_id:row?.stored?.id,message:this.state.message.trim(),payment_ref:this.state.ref.trim()},
        op==="paid"?(this.data.coursework_cutoff?"Ghi nhận phát lương kiểm thử? Không có giao dịch ngân hàng.":"Chỉ xác nhận nếu đã có chứng từ chuyển khoản thực tế. Tiếp tục?"):"Xác nhận thực hiện thao tác này?");
    }
    async reopenDispute(){
        const r=this.selected;if(!r?.stored||!this.state.note.trim()){this.toast("Nhập lý do rà soát lại.","warning");return}
        await this.mutate("/dnu/payroll/disputes/reopen",{month:this.data.month,employee_id:r.id,payroll_id:r.stored.id,reason:this.state.note,review_round:r.stored.round,employee_at:r.stored.employee_at},"Mở lại phiếu để rà soát? Phiếu sửa phải qua Giám đốc ký lại.");
    }
    get selectedDays(){const r=this.selected;if(!r)return [];return (r.days||[]).filter(d=>!this.state.selectedDay||d.date===this.state.selectedDay)}
    get calendar(){const days=this.selected?.days||[];if(!days.length)return [];const d=new Date(days[0].date+"T12:00:00+07:00");const pad=(d.getUTCDay()+6)%7;return [...Array.from({length:pad},(_,i)=>({date:"pad"+i,pad:true})),...days]}
    get personalRows(){return this.data.rows||[]}
    async respond(decision){
        const r=this.selected;if(!r)return;
        if(decision==="dispute"&&!this.state.message.trim()){this.toast("Nhập thắc mắc cụ thể.","warning");return}
        await this.mutate("/fbi/luong-cua-toi/respond",{payroll_id:r.id,decision,message:this.state.message,review_round:r.round},"Gửi phản hồi phiếu lương này?");
    }
    get reviewSelected(){return this.data.selected||{}}
    get reviewPeople(){return (this.reviewSelected.data?.people||[]).filter(p=>this.personMatch(p))}
    get reviewDays(){const p=this.reviewPeople.find(x=>x.id===this.state.reviewPerson);return p?.days||[]}
    async chooseDept(id){this.state.reviewDept=String(id);this.state.reviewPerson=null;await this.reload()}
    get reviewButtons(){const d=this.data,s=this.reviewSelected.report?.state||"new",a=[];if(!d.closed)return a;
        if(d.role==="staff"&&["new","staff_return"].includes(s))a.push(["submit","Trình Kế toán trưởng"]);
        if(d.role==="chief"&&["chief","chief_return"].includes(s))a.push(["forward","Xác nhận & trình Giám đốc"],["return","Trả Kế toán viên"]);
        if(d.role==="director"&&s==="director")a.push(["approve","Duyệt hồ sơ công"],["return","Không duyệt · Trả Kế toán trưởng"]);
        return a}
    // DNU_REVIEW_V11
    get reviewRisk(){
        if(!["staff","chief"].includes(this.data.role))return [];
        return this.reviewPeople.map(p=>{
            const days=dnuList(p.days);
            const flags=[...new Set(days.flatMap(d=>dnuList(d.flags)))].slice(0,3).join(" · ");
            return {...p,issues:dnuNum(p.issues),noData:!days.length,flags};
        }).filter(p=>p.issues>0||p.noData).sort((a,b)=>Number(b.noData)-Number(a.noData)||b.issues-a.issues||String(a.name||"").localeCompare(String(b.name||""),"vi"));
    }
    openReviewRisk(id){
        if(!this.reviewRisk.some(p=>p.id===id))return;
        this.state.reviewPerson=id;
        requestAnimationFrame(()=>requestAnimationFrame(()=>{if(!this.dead&&this.page==="review")document.querySelector(".dnu-native .dnu-v11-review-history")?.scrollIntoView({block:"start",behavior:"smooth"})}));
    }
    async reviewDo(op,bulk=false){
        const director=this.data.role==="director";
        if(director&&(!["approve","return"].includes(op)||bulk)){this.toast("Giám đốc chỉ được duyệt hoặc trả hồ sơ cho kế toán.","warning");return}
        const note=director?"":this.state.note.trim();
        if(!director&&op==="return"&&!note){this.toast("Nhập lý do trả lại.","warning");return}
        const question=director?(op==="approve"?"Duyệt hồ sơ công đã được Kế toán trưởng trình?":"Không duyệt và chuyển hồ sơ về Kế toán trưởng?"):"Xác nhận thao tác đối soát "+(bulk?"hàng loạt":"phòng ban này")+"?";
        await this.mutate("/dnu/attendance-review/do",{op,month:this.data.month,dept:bulk?"":this.state.reviewDept,note},question);
    }
    get executive(){return this.page==="overview"?this.state.directorData:this.data}
    get directorStats(){const d=this.executive;if(!d?.attendance)return [];return [
        {label:"Nhân sự đang làm việc",value:this.fmt(d.people),tone:"blue"},
        {label:"Giờ công xác nhận",value:this.fmt(d.attendance.hours),tone:"green"},
        {label:"Việc chờ Giám đốc",value:number(d.payroll?.stages?.waiting)+number(d.reports?.waiting)+number(d.requests?.count),tone:"orange"},
        {label:"Lương đã ký chưa phát",value:this.cash(d.payroll?.signed_unpaid),tone:"violet"},
    ]}
    get roster(){return (this.executive?.roster||this.data.employees||[]).filter(r=>this.personMatch(r))}
    get directorTrend(){const a=this.executive?.trend||[],max=Math.max(1,...a.map(x=>number(x.hours)));return a.map(x=>({...x,height:Math.max(1,number(x.hours)/max*100)}))}
    async showDirectorDetail(r){this.state.selected=r.id;this.state.selectedDay="";this.state.directorDetail=null;
        try{const detail=await this.get("/dnu/director/employee/data",{month:this.state.month,employee_id:r.id});if(this.state.selected===r.id&&!this.dead){this.state.directorDetail=detail;this.detailScroll()}}catch(e){this.toast(e.message,"danger")}}
    get facePeople(){return (this.data.employees||[]).filter(p=>norm(p.name+" "+p.code+" "+p.department).includes(norm(this.state.faceSearch)))}
    async startCamera(){
        if(this.stream)return;
        try{
            if(!navigator.mediaDevices?.getUserMedia)throw Error("Cần mở Odoo bằng localhost hoặc HTTPS để dùng camera.");
            this.stream=await navigator.mediaDevices.getUserMedia({video:{facingMode:"user",width:{ideal:960},height:{ideal:720}},audio:false});
            if(this.dead||this.page!=="camera"){this.stopCamera();return}
            const v=this.video();if(!v)throw Error("Không tìm thấy khung camera.");
            v.srcObject=this.stream;await v.play();this.state.cameraReady=true;this.state.photo="";
        }catch(e){this.stopCamera();this.toast(e.message,"danger")}
    }
    stopCamera(){if(this.stream){this.stream.getTracks().forEach(t=>t.stop());this.stream=null}if(!this.dead){this.state.cameraReady=false;this.state.photo=""}}
    capture(){const v=this.video();if(!v||!v.videoWidth){this.toast("Camera chưa sẵn sàng.","warning");return}
        const c=document.createElement("canvas"),scale=Math.min(1,960/v.videoWidth);c.width=Math.round(v.videoWidth*scale);c.height=Math.round(v.videoHeight*scale);c.getContext("2d").drawImage(v,0,0,c.width,c.height);this.state.photo=c.toDataURL("image/jpeg",.86).split(",")[1]}
    async faceDo(){
        const s=this.state,op=s.faceOp;
        if(["enroll","enroll_self","verify"].includes(op)&&!s.photo){this.toast("Chụp ảnh trước khi gửi.","warning");return}
        if(["enroll","issue_code","remove_admin"].includes(op)&&!s.faceEmployee){this.toast("Chọn nhân viên.","warning");return}
        if(["enroll","enroll_self"].includes(op)&&!s.consent){this.toast("Cần xác nhận đồng ý đăng ký khuôn mặt.","warning");return}
        const v=await this.mutate("/cham-cong/face/api",{op,employee:s.faceEmployee,action:s.faceAction,shift:s.faceShift,
            photo:s.photo,code:s.faceCode,consent:s.consent?"1":"0",replace:s.replace?"1":"0"},
            ["remove_admin","remove_self"].includes(op)?"Xóa mẫu khuôn mặt?":null,op!=="issue_code");
        if(v){s.faceResult=v.message||"Đã thực hiện";s.faceCode="";s.consent=false;s.replace=false;s.photo="";if(op!=="issue_code")this.stopCamera()}
    }
    get accountRows(){return (this.data.rows||[]).filter(r=>this.personMatch(r))}
    async accountDo(){
        const r=this.selected,s=this.state;if(!r?.allowed||!s.adminPassword){this.toast("Chọn tài khoản hợp lệ và nhập mật khẩu quản trị.","warning");return}
        if(s.accountOp==="password"&&(!s.password||s.password!==s.confirmPassword)){this.toast("Hai mật khẩu chưa khớp.","warning");return}
        try{await this.mutate("/cham-cong/accounts/api",{op:s.accountOp,employee:r.id,account:r.uid,
          expected_active:r.active?"1":"0",expected_employment:r.employment,admin_password:s.adminPassword,password:s.password,confirm:s.confirmPassword},"Xác nhận thay đổi tài khoản của "+r.name+"?")}
        finally{s.adminPassword="";s.password="";s.confirmPassword=""}
    }
    async refreshNotices(){
        if(!this.state.ctx||this.dead||this.noticeInFlight)return;
        this.noticeInFlight=true;const out=[];
        try{
            if(this.c.payroll&&this.c.payroll_role==="accountant"){
                const v=await this.get("/dnu/payroll/disputes");for(const r of (v.rows||v.items||[]))out.push({id:"pay"+r.id,title:r.name||"Thắc mắc lương",text:(r.month||"")+" · "+(r.phase||"Phiếu cần rà soát")+" · "+(r.text||""),page:"payroll",month:r.month,employee:r.employee_id})
            }
            if(this.c.personal){
                const v=await this.get("/fbi/luong-cua-toi/data");for(const r of (v.rows||[]).filter(r=>r.stage==="published"||r.stage==="disputed"))out.push({id:"my"+r.id,title:"Phiếu lương "+r.month,text:this.stage(r.stage),page:"personal",row:r.id})
            }
            if(this.c.director){const d=await this.get("/dnu/director/overview/data",{month:this.state.month});for(const x of (d.payroll?.pending||[]))out.push({id:"director-pay"+(x.id||x.employee_id||x.name),title:"Phiếu lương chờ ký",text:x.name||"Có phiếu chờ xác nhận",page:"payroll",month:d.month,employee:x.employee_id});for(const x of (d.reports?.pending||[]))out.push({id:"director-report"+x.id,title:"Đối soát công chờ xác nhận",text:x.name,page:"review",month:d.month,dept:x.id});}
            const v=await this.post("/cham-cong/api",{op:"load",day:this.c.today});
            for(const t of (v.tickets||[]).filter(t=>t.can_review))out.push({id:"t"+t.id,title:t.k,text:(t.employee_name||"")+" · "+(t.stage_label||t.state)+" · "+t.n,page:"requests"});
            if(!this.dead){this.state.noticeItems=out;this.state.noticeCount=out.length;this.state.noticeError=""}
        }catch(e){if(!this.dead)this.state.noticeError=e.message}
        finally{this.noticeInFlight=false}
    }
    async goNotice(n){if(n.month)this.state.month=n.month;await this.go(n.page);if(n.employee){const r=(this.data.rows||[]).find(x=>x.id===n.employee);if(r)this.select(r)}else if(n.row){const r=(this.data.rows||[]).find(x=>x.id===n.row);if(r)this.select(r)}else if(n.dept!==undefined&&n.page==="review")await this.chooseDept(n.dept)}
    async ask(q=this.state.question){
        q=String(q||"").trim();if(!q||!this.state.ctx||this.state.aiBusy)return;
        const s=this.state;
        if(q.length>1500){this.toast("Câu hỏi tối đa 1500 ký tự.","warning");return}
        const local=this.naturalReport(q);
        if(local){await this.runAIReport(local.key,local);return}
        // Only prior user questions; never forward local database answers.
        const history=s.chat.filter(x=>x.role==="user"&&(!x.local||x.typed)).slice(-6).map(x=>String(x.text||"").slice(0,1000));
        s.chat.push({role:"user",text:q});s.question="";s.aiBusy=true;this.scrollAI();
        try{
            const v=await this.post("/fbi/gemini/chat",{question:q,history:JSON.stringify(history)});
            if(!this.dead)s.chat.push({role:"ai",text:v.answer,source:v.source});
        }catch(e){if(!this.dead)s.chat.push({role:"ai",text:e.message,error:true});}
        finally{if(!this.dead){s.aiBusy=false;this.scrollAI();}}
    }
    csv(rows,headers,name){
        const body=[headers,...rows].map(row=>row.map(safeCsv).join(",")).join("\r\n");
        const url=URL.createObjectURL(new Blob(["\ufeff"+body],{type:"text/csv;charset=utf-8"}));
        const a=document.createElement("a");a.href=url;a.download=name+".csv";a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
    }
    exportCsv(){
        if(this.page==="payroll")this.csv(this.payrollRows.map(r=>[r.code,r.name,r.department,r.actual,r.standard,r.stored?.thuc_linh,this.stage(r.stored?.stage)]),["Mã","Nhân viên","Phòng ban","Công xác nhận","Công chuẩn","Thực lĩnh","Trạng thái"],"DNU-luong-"+this.state.month);
        else if(this.page==="monthly")this.csv(this.monthPeople.map(r=>[r.code,r.name,r.team,r.credit,r.hours,r.draft,r.late]),["Mã","Nhân viên","Phòng ban","Công","Giờ","Nháp","Đi muộn"],"DNU-thang-"+this.state.day.slice(0,7));
        else if(this.page==="attendance")this.csv(this.attendanceRows.map(r=>[this.person(r.e).name,r.d,this.shift(r.s),r.a,r.b,r.h,this.status(r.status)]),["Nhân viên","Ngày","Ca","Vào","Ra","Giờ","Trạng thái"],"DNU-cong-"+this.state.day);
        else if(this.page==="review")this.csv(this.reviewPeople.map(r=>[r.code,r.name,r.credit,r.hours,r.issues]),["Mã","Nhân viên","Công","Giờ","Cần đối soát"],"DNU-doi-soat-"+this.state.month);
    }
}
DnuWorkspace.template="dnu_native_hr.Workspace";
registry.category("actions").add("dnu_native_hr.workspace",DnuWorkspace);

class DnuHrAnalyticsV8 extends Component {
    props = useProps(standardActionServiceProps);
    setup(){
        this.action=useService("action");
        this.orm=useService("orm");
        this.notification=useService("notification");
        this.dead=false;
        this.state=proxy({data:null,options:[],department:0,busy:false,error:"",span:12,selected:""});
        onWillStart(()=>this.load(0));
        onWillUnmount(()=>{this.dead=true});
    }
    async load(department=this.state.department){
        if(this.dead||this.state.busy)return;
        this.state.busy=true;this.state.error="";
        try{
            const value=await this.orm.call("dashboard_nhan_su","dnu_hr8_data",[Number(department)||0]);
            if(this.dead)return;
            if(!value||!Array.isArray(value.months)||!Array.isArray(value.options))throw Error("Odoo chưa trả dữ liệu nhân sự hợp lệ.");
            this.state.data=value;this.state.options=value.options;this.state.department=value.department;this.state.selected="";
        }catch(e){
            if(!this.dead){this.state.error=e?.data?.message||e?.message||"Không tải được dữ liệu nhân sự.";this.state.data=null;}
        }finally{if(!this.dead)this.state.busy=false}
    }
    get data(){return this.state.data||{}}
    fmt(v){return new Intl.NumberFormat("vi-VN",{maximumFractionDigits:1}).format(number(v))}
    date(v){return splitDate(v)}
    percent(a,b){return number(b)>0?100*number(a)/number(b):0}
    pct(a,b){return this.fmt(this.percent(a,b))+"%"}
    go(id){return this.action.doAction(id)}
    async createEmployee(){
        try{
            const action=await this.orm.call("dashboard_nhan_su","dnu_hr8_create_action",[]);
            if(!this.dead)await this.action.doAction(action);
        }catch(e){if(!this.dead)this.notification.add(e?.data?.message||e?.message||"Không mở được hồ sơ mới.",{type:"danger"})}
    }
    openEmployee(id){
        return this.action.doAction({type:"ir.actions.act_window",name:"Hồ sơ nhân viên",res_model:"nhan_vien",res_id:id,views:[[false,"form"]],target:"current"});
    }
    get cards(){
        const d=this.data;
        return [
            {label:"Tổng hồ sơ",value:d.total,sub:"Trong phạm vi đang xem",glyph:"NV",tone:"blue",action:"nhan_su.action_nhan_vien"},
            {label:"Đang làm việc",value:d.active,sub:this.pct(d.active,d.total)+" tổng hồ sơ",glyph:"✓",tone:"teal",action:"nhan_su.action_nhan_vien"},
            {label:"Danh mục phòng ban",value:d.catalog_departments,sub:"Toàn danh mục được phép xem",glyph:"▦",tone:"blue",action:"nhan_su.action_don_vi"},
            {label:"Danh mục chức vụ",value:d.catalog_positions,sub:"Toàn danh mục được phép xem",glyph:"CV",tone:"violet",action:"nhan_su.action_chuc_vu"},
            {label:"Có chứng chỉ / bằng cấp",value:d.certified,sub:this.pct(d.certified,d.total)+" tổng hồ sơ",glyph:"★",tone:"teal",action:"nhan_su.action_danh_sach_chung_chi_bang_cap"},
            {label:"Loại chứng chỉ",value:d.cert_types,sub:"Toàn danh mục được phép xem",glyph:"CC",tone:"amber",action:"nhan_su.action_chung_chi_bang_cap"},
            {label:"Có tài khoản Odoo",value:d.accounts,sub:this.pct(d.accounts,d.total)+" tổng hồ sơ",glyph:"ID",tone:"violet",action:"nhan_su.action_nhan_vien"},
            {label:"Lịch sử công tác",value:d.history,sub:"Bản ghi trong phạm vi",glyph:"◷",tone:"amber",action:"nhan_su.action_lich_su_cong_tac"}
        ];
    }
    get departmentRows(){return dnuList(this.data.departments)}
    get positionRows(){return dnuList(this.data.positions).slice(0,8)}
    get statusRing(){
        const colors=["#12a28c","#f4a23d","#e26984","#9aaec9"];
        const total=dnuList(this.data.status).reduce((s,r)=>s+number(r.value),0);
        let at=0;const slices=dnuList(this.data.status).map((r,i)=>{
            const start=at;at+=this.percent(r.value,total);
            return {...r,color:colors[i%colors.length],start,end:at};
        });
        const stops=slices.filter(s=>s.value>0).map(s=>s.color+" "+s.start+"%, "+s.color+" "+s.end+"%");
        return {total,slices,gradient:stops.length?"conic-gradient("+stops.join(",")+")":"#e8eef6"};
    }
    get hireTrend(){
        const rows=dnuList(this.data.months).slice(-this.state.span),peak=Math.max(0,...rows.map(r=>number(r.value)));
        const max=Math.max(1,Math.ceil(peak/4)*4),line=dnuV8Line(rows,max);
        const selected=line.points.find(p=>p.key===this.state.selected)||line.points.at(-1)||null;
        return {rows,max,line,selected,total:rows.reduce((n,r)=>n+number(r.value),0)};
    }
}
DnuHrAnalyticsV8.template="dnu_native_hr.HrAnalyticsV8";
registry.category("actions").add("dnu_native_hr.hr_analytics_v8",DnuHrAnalyticsV8);


// DNU_SCROLL_V9
