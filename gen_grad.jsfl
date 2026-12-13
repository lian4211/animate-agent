// gen_grad.jsfl —— 让 Animate 自己生成线性渐变，另存后读基准 XML
var LOG = "file:///D|/an-toolkit/probe/gen_grad.log";
var buf = "";
function L(s){ buf += s + "\n"; FLfile.write(LOG, buf); }
function safe(tag, fn){
    try { var v = fn(); L("  ok   " + tag + (v === undefined || v === null ? "" : " => " + v)); return v; }
    catch(e){ L("  FAIL " + tag + " : " + e.message); return null; }
}

fl.showIdleMessage(false);
L("=== GEN GRAD ===");

var doc = fl.createDocument();
doc.width = 640; doc.height = 480; doc.frameRate = 24;
var tl = doc.getTimeline();

/* 线性渐变（水平） via setCustomFill box 矩阵 */
safe("fill linear", function(){
    doc.setCustomFill({
        style: "linearGradient",
        colorArray: [0x0E7BD6, 0x67C7F2],
        positionArray: [0, 1],
        
    });
    return "ok";
});

/* 矩形 API 坏 → 用超宽椭圆近似矩形 */
safe("shape1", function(){
    doc.addNewOval({left:-600, top:20, right:900, bottom:200}, false, true);
    return "ok";
});

safe("fill radial", function(){
    doc.setCustomFill({
        style: "radialGradient",
        colorArray: [0xFFF6D8, 0xFFD166, 0xF59E0B],
        positionArray: [0, 0.6, 1],
        
    });
    return "ok";
});

safe("shape2", function(){
    doc.addNewOval({left:380, top:240, right:600, bottom:460}, false, true);
    return "ok";
});

safe("save", function(){
    return fl.saveDocument(doc, "file:///D|/an-toolkit/probe/grad_ref.fla");
});
L("=== DONE ===");
