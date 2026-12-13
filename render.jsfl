// render.jsfl —— 编译桥 + 渲染桥：打开 fla → publish → 导出当前帧 PNG
// 用法：把目标 fla 写死在下方 TARGET，由 bridge 脚本改写本文件后调用
var LOG = "file:///D|/an-toolkit/bridge/render.log";
var buf = "";
function L(s){ buf += s + "\n"; FLfile.write(LOG, buf); }

fl.showIdleMessage(false);
L("=== RENDER ===");

var doc = fl.openDocument("file:///D|/an-toolkit/probe/test2.fla");
if (!doc) { L("OPEN FAILED"); }
else {
    doc.exportPNG("file:///D|/an-toolkit/bridge/render_test2.png", true);
    L("exported png");
    doc.publish();
    L("published");
}
L("=== DONE ===");
