// Playwright observer, installed outside the downloaded game. Do not count
// idle browser callbacks as game frames. One sample per rAF with WebGL work.
(() => {
    const gl = WebGL2RenderingContext.prototype;
    let draws = 0;
    for (const name of ["drawArrays", "drawElements", "drawArraysInstanced", "drawElementsInstanced"]) {
        const original = gl[name];
        gl[name] = function (...args) {
            draws++;
            return original.apply(this, args);
        };
    }

    const frames = [], changes = [];
    let active = false, input, mode = "walk";
    window.addEventListener("keydown", event => {
        if (event.code === "KeyA") active = true;
        if (event.code === "KeyE") input = {at: performance.now(), frame: frames.length};
    }, true);

    function tick(t) {
        if (active && draws) {
            frames.push([Math.round(t * 1000), draws]);
            if (input) {
                const state = JSON.parse(JSON.parse(localStorage.getItem(window.h44Key)).payload);
                if (state.mode_id !== mode) {
                    mode = state.mode_id;
                    changes.push({
                        mode, start: input.frame, end: frames.length - 1,
                        latency_ms: Math.round((performance.now() - input.at) * 1000) / 1000,
                    });
                    input = null;
                }
            }
        }
        draws = 0;
        requestAnimationFrame(tick);
    }
    requestAnimationFrame(tick);
    window.h44Read = () => ({
        frames, changes, dpr: devicePixelRatio,
        viewport: [innerWidth, innerHeight],
        transfer: Object.fromEntries(performance.getEntriesByType("resource")
            .filter(r => /\.(wasm|pck|js)$/.test(r.name))
            .map(r => [r.name.split("/").pop(), [r.transferSize, r.decodedBodySize]])),
    });
})();
