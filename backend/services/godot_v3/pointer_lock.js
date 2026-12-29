// Only the active Godot router may request capture, after an unhandled click.
// Browser events still run when a hidden tab stops ticking the game.
window.KotodamaPointer = (() => {
    let state = "free";
    let timer;
    let canvas;
    const focused = () => !document.hidden && document.hasFocus();
    const ownsLock = () => canvas && document.pointerLockElement === canvas;

    function release(next = "free") {
        clearTimeout(timer);
        state = next;
        if (ownsLock()) document.exitPointerLock();
    }

    function denied() {
        if (state === "pending") release("denied");
    }

    function request() {
        if (!focused() || state === "pending" || state === "locked") return;
        canvas = document.querySelector("canvas");
        state = "pending";
        timer = setTimeout(denied, 2500);
        try {
            // Some browsers signal failure only through pointerlockerror.
            const attempt = timer;
            canvas.requestPointerLock()?.catch(() => {
                if (timer === attempt) denied();
            });
        } catch {
            denied();
        }
    }

    document.addEventListener("pointerlockerror", denied);
    document.addEventListener("pointerlockchange", () => {
        if (ownsLock()) {
            if (!focused() || state !== "pending") {
                release(); // Late grant after blur, mode switch or timeout.
                return;
            }
            clearTimeout(timer);
            state = "locked";
        } else if (state === "locked") {
            release();
        }
    });
    window.addEventListener("keydown", event => {
        if (event.key === "Escape" && (state === "locked" || state === "pending")) {
            event.stopImmediatePropagation(); // One Esc must not also toggle H08 pause.
            release();
        }
    }, true);
    for (const event of ["blur", "pagehide"]) window.addEventListener(event, () => release());
    document.addEventListener("visibilitychange", () => {
        if (document.hidden) release();
    });
    return {request, release, get state() { return focused() ? state : "blurred"; }};
})();
