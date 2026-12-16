// introspect.jsfl —— 列出 Timeline / Layer / Frame / Document 的可用属性与方法
var ROOT = "file:///C|/Users/a1370/WorkBuddy AI/2026-12-16-11-38-56/animate-agent/spikes/out";
var LOG = ROOT + "/introspect.log";
var buf = "";
function L(s){ buf += s + "\n"; FLfile.write(LOG, buf); }
fl.showIdleMessage(false);
try {
    var doc = fl.openDocument(ROOT + "/s2_linear/s2.fla");
    var tl = doc.getTimeline();
    var layer = tl.layers[0];
    var f0 = layer.frames[0];
    function dump(label, obj) {
        var a = [];
        for (var k in obj) { try { a.push(k + "=" + typeof obj[k]); } catch (e) { a.push(k + "=?"); } }
        L(label + ": " + a.join(", "));
    }
    dump("timeline", tl);
    dump("layer", layer);
    dump("frame0", f0);
    dump("doc", doc);
    try { L("typeof tl.setFrameProperty=" + typeof tl.setFrameProperty); } catch (e) {}
    try { L("typeof tl.getFrameProperty=" + typeof tl.getFrameProperty); } catch (e) {}
} catch (e) { L("FATAL " + e.message); }
L("=== DONE ===");
fl.quit(false);
