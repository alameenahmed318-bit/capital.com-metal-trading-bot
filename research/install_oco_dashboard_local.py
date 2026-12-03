"""Safe local OCO dashboard patch. Does not restart the server or trade."""
import json, subprocess, sys, tempfile, shutil, ast, os
from pathlib import Path
from datetime import datetime
PATCHES=json.loads("{\"marketplace/backend/app.py\":[[\"                clean_pm[\\\"entry_max_deviation_atr\\\"]=entry_max_deviation_atr\",\"                clean_pm[\\\"entry_max_deviation_atr\\\"]=entry_max_deviation_atr\\n                # Entry-order policy is independent of the AI/controller mode.\\n                order_mode=str(pm.get(\\\"entry_order_mode\\\",prior_pm.get(\\\"entry_order_mode\\\",\\\"DIRECT\\\"))).upper()\\n                offset=finite_number(pm.get(\\\"oco_offset_atr\\\",prior_pm.get(\\\"oco_offset_atr\\\",0.10)),-1)\\n                if order_mode not in (\\\"DIRECT\\\",\\\"OCO\\\") or not 0.05<=offset<=5.0:\\n                    return self.send_json(400,{\\\"error\\\":\\\"طريقة الدخول أو مسافة الأوامر المعلقة غير صالحة\\\"})\\n                clean_pm[\\\"entry_order_mode\\\"]=order_mode\\n                clean_pm[\\\"oco_offset_atr\\\"]=offset\"],[\"            output_signal=signal if ready else (\\\"WAIT\\\" if signal in (\\\"BUY\\\",\\\"SELL\\\") else signal)\",\"            order_pm=control_settings.get(\\\"position_management\\\") or {}\\n            entry_order_mode=order_pm.get(\\\"entry_order_mode\\\",\\\"DIRECT\\\")\\n            if entry_order_mode not in (\\\"DIRECT\\\",\\\"OCO\\\") or (entry_order_mode==\\\"OCO\\\" and item.get(\\\"entry_oco_capable\\\") is not True):\\n                ready=False\\n                gate={**gate,\\\"approved\\\":False,\\\"status\\\":\\\"WAIT\\\",\\\"authorization_id\\\":None,\\\"expires_at_unix\\\":0,\\n                      \\\"reason_ar\\\":\\\"الأوامر المعلقة تحتاج عميل MT5 V3.11 المتوافق\\\"}\\n            output_signal=signal if ready else (\\\"WAIT\\\" if signal in (\\\"BUY\\\",\\\"SELL\\\") else signal)\"],[\"                \\\"entry_council_mode\\\":mode,\\\"master\\\":decision.get(\\\"master\\\",{}),\",\"                \\\"entry_council_mode\\\":mode,\\\"master\\\":decision.get(\\\"master\\\",{}),\\n                \\\"entry_order_mode\\\":entry_order_mode,\\\"oco_offset_atr\\\":order_pm.get(\\\"oco_offset_atr\\\",0.10),\"],[\"                    \\\"smart_profit_capable\\\":data.get(\\\"smart_profit_capable\\\") is True,\",\"                    \\\"entry_oco_capable\\\":data.get(\\\"entry_oco_capable\\\") is True,\\n                    \\\"entry_order_mode_active\\\":data.get(\\\"entry_order_mode_active\\\") if data.get(\\\"entry_order_mode_active\\\") in (\\\"DIRECT\\\",\\\"OCO\\\") else None,\\n                    \\\"smart_profit_capable\\\":data.get(\\\"smart_profit_capable\\\") is True,\"],[\"                return self.send_json(200,{\\\"client_id\\\":client_id,\\\"settings\\\":settings,\\n                    \\\"smart_profit_capable\\\":\",\"                return self.send_json(200,{\\\"client_id\\\":client_id,\\\"settings\\\":settings,\\n                    \\\"entry_oco_capable\\\":bool(item and item.get(\\\"entry_oco_capable\\\") is True and 0<=(datetime.now(timezone.utc)-item[\\\"received_at\\\"]).total_seconds()<=30),\\n                    \\\"entry_order_mode_active\\\":(item or {}).get(\\\"entry_order_mode_active\\\") if item and 0<=(datetime.now(timezone.utc)-item[\\\"received_at\\\"]).total_seconds()<=30 else None,\\n                    \\\"smart_profit_capable\\\":\"],[\"                if not confirmation[\\\"approved\\\"]:reason=confirmation[\\\"reason_ar\\\"]\",\"                order_pm=settings.get(\\\"position_management\\\") or {}\\n                order_mode=order_pm.get(\\\"entry_order_mode\\\",\\\"DIRECT\\\")\\n                if order_mode not in (\\\"DIRECT\\\",\\\"OCO\\\") or (order_mode==\\\"OCO\\\" and item.get(\\\"entry_oco_capable\\\") is not True):\\n                    ready=False\\n                    gate={**gate,\\\"approved\\\":False,\\\"reason_ar\\\":\\\"الأوامر المعلقة تحتاج عميل MT5 V3.11 المتوافق\\\"}\\n                if not confirmation[\\\"approved\\\"]:reason=confirmation[\\\"reason_ar\\\"]\"]],\"marketplace/backend/client_access.py\":[[\"          \\\"authorization_id\\\",\\\"authorization_expires_at\\\")\",\"          \\\"authorization_id\\\",\\\"authorization_expires_at\\\",\\\"entry_order_mode\\\",\\\"oco_offset_atr\\\")\"],[\"\\\"master_reentry_close_time\\\")\",\"\\\"master_reentry_close_time\\\",\\\"entry_order_mode\\\",\\\"oco_offset_atr\\\")\"]],\"trade-management.html\":[[\"  <div class=\\\"entry-guard-panel\\\">\",\"  <div class=\\\"entry-guard-panel\\\" id=\\\"entryOrderPanel\\\">\\n   <div class=\\\"sl-settings-head\\\"><div><b>طريقة فتح الصفقات</b><small>اختيار طريقة الدخول من المشروع — لكل سوق بصورة مستقلة</small></div></div>\\n   <div class=\\\"entry-guard-grid\\\">\\n    <label for=\\\"entryOrderMode\\\">طريقة الدخول\\n     <select id=\\\"entryOrderMode\\\"><option value=\\\"DIRECT\\\">الدخول المباشر</option><option value=\\\"OCO\\\">BUY STOP + SELL STOP (OCO)</option></select>\\n    </label>\\n    <label for=\\\"ocoOffsetAtr\\\">مسافة الأمر عن السعر (ATR)\\n     <input id=\\\"ocoOffsetAtr\\\" type=\\\"number\\\" min=\\\"0.05\\\" max=\\\"5\\\" step=\\\"0.05\\\" value=\\\"0.10\\\" inputmode=\\\"decimal\\\" lang=\\\"en\\\" dir=\\\"ltr\\\">\\n    </label>\\n   </div>\\n   <p class=\\\"section-note\\\" id=\\\"entryOrderStatus\\\">بانتظار إعدادات العميل.</p>\\n   <p class=\\\"section-note\\\">في OCO: إلغاء الأمر المعاكس إلزامي عند التنفيذ، لا زوج جديد أثناء وجود صفقة، وإعادة الأوامر بعد الإغلاق وإشارة جديدة. يحتاج EA V3.11؛ الإلغاء ليس ذرياً عند الوسيط.</p>\\n  </div>\\n  <div class=\\\"entry-guard-panel\\\">\"],[\"حفظ إعدادات التعزيز والتبريد</button>\",\"حفظ إعدادات الدخول والتعزيز والتبريد</button>\"],[\"/trade-management.js?v=smart-runner-v307-20261128\",\"/trade-management.js?v=entry-oco-v311-20261203\"]],\"trade-management.js\":[[\" $(\\\"entryMaxDeviationAtr\\\").value=Number(pm.entry_max_deviation_atr??0.5);\",\" $(\\\"entryMaxDeviationAtr\\\").value=Number(pm.entry_max_deviation_atr??0.5);\\n $(\\\"entryOrderMode\\\").value=pm.entry_order_mode===\\\"OCO\\\"?\\\"OCO\\\":\\\"DIRECT\\\";\\n $(\\\"ocoOffsetAtr\\\").value=Number(pm.oco_offset_atr??0.10);\\n $(\\\"entryOrderStatus\\\").textContent=d.entry_oco_capable===true?\\\"EA متوافق — الوضع الذي أبلغ عنه MT5: \\\"+(d.entry_order_mode_active||\\\"بانتظار التحديث\\\"):\\\"EA V3.11 غير مؤكد — عند اختيار OCO يتوقف الدخول حتى يتصل العميل المتوافق.\\\";\"],[\"  entry_max_deviation_atr:Number($(\\\"entryMaxDeviationAtr\\\").value),\",\"  entry_max_deviation_atr:Number($(\\\"entryMaxDeviationAtr\\\").value),\\n  entry_order_mode:$(\\\"entryOrderMode\\\").value,\\n  oco_offset_atr:Number($(\\\"ocoOffsetAtr\\\").value),\"],[\" if(!Number.isInteger(cfg.entry_max_delay_bars)\",\" if(![\\\"DIRECT\\\",\\\"OCO\\\"].includes(cfg.entry_order_mode)||!Number.isFinite(cfg.oco_offset_atr)||cfg.oco_offset_atr<0.05||cfg.oco_offset_atr>5){$(\\\"pmMessage\\\").textContent=\\\"مسافة الأوامر المعلقة من 0.05 إلى 5 ATR.\\\";return;}\\n if(!Number.isInteger(cfg.entry_max_delay_bars)\"],[\"جارٍ حفظ إعدادات التعزيز والتبريد…\",\"جارٍ حفظ إعدادات الدخول والتعزيز والتبريد…\"]]}")
EA="mt5_client/ALZOOL_Multi_Market_Client_V311_SELECTABLE.mq5"
BASE="38d59799c3522d7086a259fe3d9e5ac5a5fba35e"

def main():
    root=Path.home()/"AL-ZOOL-LOCAL"
    if not (root/".git").exists():
        raise RuntimeError("AL-ZOOL-LOCAL git working copy not found")
    changes={}
    originals={}
    for name,ops in PATCHES.items():
        p=root/name
        before=p.read_bytes()
        text=before.decode("utf-8-sig").replace("\r\n","\n")
        for a,b in ops:
            if b in text:
                continue
            if text.count(a)!=1:
                raise RuntimeError("Local file differs; no files changed: "+name+" anchor "+a[:80])
            text=text.replace(a,b,1)
        if name.endswith(".py"):
            ast.parse(text,filename=name)
            compile(text,name,"exec")
        originals[p]=before
        if text!=before.decode("utf-8-sig").replace("\r\n","\n"):
            changes[p]=text.encode("utf-8")
    ea_bytes=subprocess.check_output(["git","show",BASE+":"+EA],cwd=root)
    assert b'entry_oco_capable' in ea_bytes and b'BuyStop(' in ea_bytes and b'SellStop(' in ea_bytes
    p=root/EA
    if p.exists():
        originals[p]=p.read_bytes()
        if originals[p]!=ea_bytes: raise RuntimeError("EA destination already exists with different content")
    else:
        originals[p]=None
        changes[p]=ea_bytes
    if not changes:
        print("ALREADY INSTALLED: all dashboard patch anchors and EA verified.");return
    backup=root/"backups"/("oco-dashboard-"+datetime.now().strftime("%Y%m%d-%H%M%S-%f"))
    for p in changes:
        if originals[p] is not None:
            dest=backup/p.relative_to(root);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(originals[p])
    backup.mkdir(parents=True,exist_ok=True)
    written=[]
    try:
        for p,data in changes.items():
            p.parent.mkdir(parents=True,exist_ok=True)
            written.append(p)
            temp=p.with_name(p.name+".oco-tmp")
            temp.write_bytes(data)
            os.replace(temp,p)
        for p,data in changes.items():
            assert p.read_bytes()==data
        node=shutil.which("node")
        if node:
            subprocess.run([node,"--check",str(root/"trade-management.js")],check=True,cwd=root)
        for pattern in ("test_owner_decisions.py","test_btc_market_gate.py"):
            subprocess.run([sys.executable,"-m","unittest","discover","-s","tests","-p",pattern],check=True,cwd=root)
    except BaseException:
        for p in reversed(written):
            if originals[p] is None: p.unlink(missing_ok=True)
            else: p.write_bytes(originals[p])
        raise
    print("BACKUP:",backup)
    print("SUCCESS: dashboard patch installed; existing strategy-only edits retained.")
    print("EA SOURCE:",root/EA)
    print("No server restart, database changes or trades. EA must be compiled and attached manually.")
if __name__=="__main__":
    main()
