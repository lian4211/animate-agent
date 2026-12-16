// gen_easing.jsfl —— 让 Animate 自己写出带缓动的补间，逆向 easing 在 XFL 中的规范写法
// 分别设置 tweenEasing=-100 与 +100，各存一份 FLA 供解析
var ROOT = "file:///C|/Users/a1370/WorkBuddy AI/2026-12-16-11-38-56/animate-agent/spikes/out";
var LOG = ROOT + "/gen_easing.log";
var buf = "";
function L(s){ buf += s + "\n"; FLfile.write(LOG, buf); }
fl.showIdleMessage(false);
L("=== gen_easing " + Date() + " ===");
try {
    var vals = [-100, 100];
    for (var i = 0; i < vals.length; i++) {
        var v = vals[i];
        var src = ROOT + "/s2_linear/s2.fla";
        var dst = ROOT + "/gen_easing_" + (v < 0 ? "m" : "p") + Math.abs(v) + ".fla";
        if (FLfile.exists(dst)) FLfile.remove(dst);
        FLfile.copy(src, dst);
        var doc = fl.openDocument(dst);
        var tl = doc.getTimeline();
        tl.setFrameProperty("tweenEasing", v, 0, 0);
        var f0 = tl.layers[0].frames[0];
        L("set " + v + " -> readback tweenEasing=" + f0.tweenEasing);
        doc.save();
        var t0 = (new Date()).getTime();
        while ((new Date()).getTime() - t0 < 1200) {}
        fl.closeDocument(doc, false);
    }
    L("saved");
} catch (e) { L("FATAL " + e.message); }
L("=== DONE ===");
fl.quit(false);
