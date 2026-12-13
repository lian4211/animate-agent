// gen_shape.jsfl —— 生成基准形状，另存为未压缩 XFL 目录，供语法逆向
var LOG = "file:///D|/an-toolkit/probe/shape.log";
var buf = "";
function L(s){ buf += s + "\n"; FLfile.write(LOG, buf); }
function safe(tag, fn){
    try { var v = fn(); L("  ok   " + tag + (v === undefined || v === null ? "" : " => " + v)); return v; }
    catch(e){ L("  FAIL " + tag + " : " + e.message); return null; }
}

fl.showIdleMessage(false);
L("=== GEN SHAPE ===");

var doc = fl.createDocument();
doc.width = 640; doc.height = 480; doc.frameRate = 24;

var tl = doc.getTimeline();

/* 用 setCustomFill 画椭圆（曲线）+ 直线，覆盖直线/曲线/多填充三种语法 */
safe("ellipse red", function(){
    doc.setCustomFill({style:"solid", color:"#FF0000"});
    doc.addNewOval({left:50, top:50, right:170, bottom:130}, false, true);
    return doc.selection.length;
});

safe("line blue", function(){
    doc.setStrokeColor("#0000FF");
    doc.addNewLine({x:220, y:60}, {x:380, y:200});
    return "ok";
});

safe("oval green (stroke only)", function(){
    doc.setStrokeColor("#00AA00");
    doc.addNewOval({left:420, top:80, right:540, bottom:180}, true, false);
    return "ok";
});

safe("save as XFL dir", function(){
    return fl.saveDocument(doc, "file:///D|/an-toolkit/probe/shape_ref.xfl");
});

/* 同时存一份压缩 fla */
safe("save as fla", function(){
    return fl.saveDocument(doc, "file:///D|/an-toolkit/probe/shape_ref.fla");
});

L("=== DONE ===");
