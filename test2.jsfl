var LOG = "file:///D|/an-toolkit/probe/test2.log";
var buf = "";
function L(s){ buf += s + "\n"; FLfile.write(LOG, buf); }
fl.showIdleMessage(false);
L("=== TEST2 ===");
var doc = fl.openDocument("file:///D|/an-toolkit/probe/test2.fla");
if (!doc) { L("OPEN FAILED"); }
else {
    L("opened " + doc.width + "x" + doc.height);
    var f0 = doc.getTimeline().layers[0].frames[0];
    L("elements=" + f0.elements.length);
    for (var i = 0; i < f0.elements.length; i++) {
        var e = f0.elements[i];
        var b = "";
        try { b = e.left + "," + e.top + " -> " + e.right + "," + e.bottom; } catch(er){ b = "?"; }
        L("  [" + i + "] " + e.elementType + " " + b);
    }
    doc.publish();
    L("published swf=" + FLfile.getSize("file:///D|/an-toolkit/probe/test2.swf"));
}
L("=== DONE ===");
