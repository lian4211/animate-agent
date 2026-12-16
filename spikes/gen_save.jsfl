// gen_save.jsfl —— 打开现有 FLA 原样另存，观察 Animate 自己写出的补间帧 XML（逆向 easing 格式）
var ROOT = "file:///C|/Users/a1370/WorkBuddy AI/2026-12-16-11-38-56/animate-agent/spikes/out";
var LOG = ROOT + "/gen_save.log";
var buf = "";
function L(s){ buf += s + "\n"; FLfile.write(LOG, buf); }
fl.showIdleMessage(false);
L("=== gen_save " + Date() + " ===");
try {
    var doc = fl.openDocument(ROOT + "/s2_linear/s2.fla");
    L("opened=" + (doc ? "yes" : "no"));
    var tl = doc.getTimeline();
    var f0 = tl.layers[0].frames[0];
    L("frame props: " + f0);
    L("duration=" + f0.duration + " startFrame=" + f0.startFrame + " tweenType=" + f0.tweenType);
    try { L("easing=" + f0.easing); } catch (e1) { L("read easing ERR " + e1.message); }
    fl.saveDocument(doc, ROOT + "/gen_save.fla");
    L("saved");
} catch (e) { L("FATAL " + e.message); }
L("=== DONE ===");
fl.quit(false);
