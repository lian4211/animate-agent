// test_open.jsfl —— 验证手写 XFL 能否被 Animate 打开并编译
var LOG = "file:///D|/an-toolkit/probe/test.log";
var buf = "";
function L(s){ buf += s + "\n"; FLfile.write(LOG, buf); }

fl.showIdleMessage(false);
L("=== TEST OPEN ===");

var doc = fl.openDocument("file:///D|/an-toolkit/probe/min.fla");
if (!doc) {
    L("OPEN FAILED: openDocument returned null");
} else {
    L("opened name=" + doc.name + " size=" + doc.width + "x" + doc.height);
    var tl = doc.getTimeline();
    L("layers=" + tl.layers.length);
    L("layer0=" + tl.layers[0].name + " frames=" + tl.layers[0].frames.length);
    var f0 = tl.layers[0].frames[0];
    L("frame0 elements=" + (f0.elements ? f0.elements.length : "null"));
    if (f0.elements && f0.elements.length) {
        var e = f0.elements[0];
        L("el0 type=" + e.elementType);
        try { L("  bounds=" + e.left + "," + e.top + "," + e.right + "," + e.bottom); } catch(err){}
    }
    doc.publish();
    L("published swf=" + FLfile.getSize("file:///D|/an-toolkit/probe/min.swf"));
}
L("=== DONE ===");
