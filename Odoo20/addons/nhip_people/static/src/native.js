import { registry } from "@web/core/registry";
registry.category("services").add("nhip_people.sidebar", {
 dependencies:["menu"],
 start(env,{menu}){
    let panel,trigger,frame;
    function render(){
        frame=0;
        const brand=document.querySelector('.o_menu_brand[data-menu-xmlid="nhan_su.menu_root"]');
        if(!brand || window.innerWidth<992){
            panel?.remove(); trigger?.remove(); panel=null;
            document.body.classList.remove("nhipActive","nhipCollapsed");
            return;
        }
        if(panel)return;
        const root=menu.getApps().find(m=>m.xmlid==="nhan_su.menu_root");
        if(!root)return;
        const items=menu.getMenuAsTree(root.id).childrenTree;
        if(!items.length)return;
        panel=document.createElement("aside"); panel.id="nhipBar";
        trigger=document.createElement("button"); trigger.id="nhipToggle"; trigger.textContent="☰"; trigger.title="Ẩn hoặc mở menu nhân sự";
        const fold=v=>{
            document.body.classList.toggle("nhipCollapsed",v);
            trigger.setAttribute("aria-expanded",String(!v));
            localStorage.setItem("nhipFold",v?"1":"0");
        };
        trigger.onclick=()=>fold(!document.body.classList.contains("nhipCollapsed"));
        fold(localStorage.getItem("nhipFold")==="1");
        const add=(name,fn)=>{
            const b=document.createElement("button"); b.textContent=name;b.onclick=fn;panel.append(b);
        };
        add("Nhịp  /  Nhân sự",()=>location.assign("/nhan-su"));
        for(const m of items){
            add(m.name,()=>menu.selectMenu(m));
        }
        add("←   Về chấm công",()=>location.assign("/cham-cong"));
        document.body.append(panel,trigger);
        document.body.classList.add("nhipActive");
    }
    const tick=()=>{if(!frame)frame=requestAnimationFrame(render);};
    new MutationObserver(tick).observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:["data-menu-xmlid"]});
    window.addEventListener("resize",tick);tick();
 }
});
