// Center Plasma on-screen messages (OSD) on their screen (#154). Plasma places them low and has no setting.
// The screen-time engine shows its 5 and 1 minute warnings as OSD messages; kids see them in the middle.
function center(w) {
    var a = workspace.clientArea(KWin.FullScreenArea, w);
    var g = w.frameGeometry;
    var x = Math.round(a.x + (a.width - g.width) / 2);
    var y = Math.round(a.y + (a.height - g.height) / 2);
    if (g.x !== x || g.y !== y) {
        w.frameGeometry = {x: x, y: y, width: g.width, height: g.height};
    }
}

function track(w) {
    if (!w.onScreenDisplay) {
        return;
    }
    center(w);
    w.frameGeometryChanged.connect(function () { center(w); });
}

workspace.windowList().forEach(track);
workspace.windowAdded.connect(track);
