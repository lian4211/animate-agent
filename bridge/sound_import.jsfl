// sound_import.jsfl —— 向工程导入音频并设置 AS 链接类（Animate 自己写入规范格式）
// 读取 task.json: {"fla": "...", "wav": "...", "linkage": "MusicBg", "in_first_frame": true}
// 说明：手写 XFL 的 DOMSoundItem 会被 Animate 静默拒解析，声音必须走本脚本由
// Animate 原生导入后再保存。ROOT 由 bridge.py 的 write_task 自动改写。
var ROOT = "file:///D|/an-toolkit/bridge";
var TASK = ROOT + "/task.json";
var LOG = ROOT + "/sound_import_result.txt";
var STEP = ROOT + "/sound_import_step.txt";
function L(s){ FLfile.write(LOG, FLfile.read(LOG) + s + "\n"); }
function S(s){ FLfile.write(STEP, s); }

fl.showIdleMessage(false);
try {
    var raw = FLfile.read(TASK);
    if (!raw) throw new Error("no task file");
    var task = eval("(" + raw + ")");
    if (!task.wav) throw new Error("task.wav missing");

    var dom = fl.openDocument(toUri(task.fla));
    if (!dom) throw new Error("openDocument failed");
    S("opened");
    L("opened, layers=" + dom.getTimeline().layers.length);

    function toUri(p){
        return "file:///" + p.replace(/\\/g, "/").replace(/^([A-Za-z]):/, "$1|");
    }

    var lib = dom.library;
    if (!lib.itemExists(task.wav.split("/").pop().split("\\").pop())) {
        var ok = dom.importFile(toUri(task.wav));
        L("importFile -> " + ok);
        if (!ok) throw new Error("importFile failed");
    }
    S("imported");

    var linkage = task.linkage || "BgSound";
    var found = 0;
    var items = lib.items;
    for (var i = 0; i < items.length; i++) {
        if (items[i].itemType === "sound") {
            items[i].linkageExportForAS = true;
            items[i].linkageExportInFirstFrame =
                (task.in_first_frame === undefined) ? true : !!task.in_first_frame;
            items[i].linkageClassName = linkage;
            L("linkage set on: " + items[i].name + " -> " + linkage);
            found++;
        }
    }
    L("sound items linked: " + found);
    if (found === 0) throw new Error("no sound item in library");
    S("linked");

    dom.save();
    S("saved");
    L("saved ok");
} catch (e) {
    L("ERROR: " + (e.message || String(e)));
    S("error");
}
FLfile.write(LOG, FLfile.read(LOG));
fl.quit(false);
