// run.jsfl —— 通用编译/渲染桥（工具链 bridge 模块）
// 读取 task.json，执行 open/render/publish，写出 result.json
// ROOT 由 bridge.py 的 write_task 在每次运行前自动改写为本机 bridge 目录
var ROOT = "file:///D|/an-toolkit/bridge";
var TASK = ROOT + "/task.json";
var RESULT = ROOT + "/result.json";
var LOG = ROOT + "/bridge.log";
var buf = "";
function L(s){ buf += s + "\n"; FLfile.write(LOG, buf); }

fl.showIdleMessage(false);
L("=== BRIDGE " + Date() + " ===");

function toUri(p){
    return "file:///" + p.replace(/\\/g, "/").replace(/^([A-Za-z]):/, "$1|");
}

var raw = FLfile.read(TASK);
if (!raw) { FLfile.write(RESULT, '{"ok":false,"error":"no task file"}'); }
else {
    var task = eval("(" + raw + ")");
    var res = {ok: false};

    try {
        var doc = fl.openDocument(toUri(task.fla));
        if (!doc) { throw new Error("openDocument failed"); }
        res.opened = true;
        res.width = doc.width; res.height = doc.height;
        var tl = doc.getTimeline();
        res.layers = tl.layers.length;
        var lf = tl.layers[0].frames;
        res.frames = lf.length ? (lf[lf.length - 1].startFrame + lf[lf.length - 1].duration) : 0;
        res.elements = tl.layers[0].frames[0] && tl.layers[0].frames[0].elements
                       ? tl.layers[0].frames[0].elements.length : 0;

        if (task.render_png) {
            doc.exportPNG(toUri(task.render_png), true);
            res.rendered = true;
        }
        if (task.publish) {
            doc.publish();
            var swfUri = toUri(task.swf || task.fla.replace(/\.fla$/i, ".swf"));
            res.swf_size = FLfile.getSize(swfUri);
        }
        res.ok = true;
    } catch (e) {
        res.error = e.message || String(e);
    }

    var out = '{';
    var parts = [];
    for (var k in res) {
        var v = res[k];
        parts.push('"' + k + '":' + (typeof v === "string" ? '"' + v.replace(/"/g, '\\"') + '"' : v));
    }
    out += parts.join(",") + '}';
    FLfile.write(RESULT, out);
    L("result=" + out);
}
L("=== BRIDGE DONE ===");
// 任务完成后正常退出：不残留 Animate 进程，工作区布局可正常保存
fl.quit(false);
