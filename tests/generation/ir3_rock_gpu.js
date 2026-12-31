// Only the separate uncapped browser installs this observer. Measure from the
// first WebGL draw to the end of its rAF callback. Never wait in a draw call.
(() => {
    const raf = window.requestAnimationFrame.bind(window);
    let gl, ext, remaining = 0, draws = 0, query = null;
    const pending = [];
    const proto = WebGL2RenderingContext.prototype;
    for (const name of ["drawArrays", "drawElements", "drawArraysInstanced", "drawElementsInstanced"]) {
        const draw = proto[name];
        proto[name] = function (...args) {
            if (remaining && this === gl) {
                if (draws === 0) {
                    query = gl.createQuery();
                    gl.beginQuery(ext.TIME_ELAPSED_EXT, query);
                }
                draws++;
            }
            return draw.apply(this, args);
        };
    }
    window.requestAnimationFrame = callback => raf(t => {
        callback(t);
        if (query) {
            gl.endQuery(ext.TIME_ELAPSED_EXT);
            pending.push([Math.round(t * 1000), draws, query]);
            query = null;
            draws = 0;
            remaining--;
        }
    });
    window.measureRocks = async count => {
        gl = document.querySelector("canvas").getContext("webgl2");
        ext = gl.getExtension("EXT_disjoint_timer_query_webgl2");
        if (!ext) throw new Error("Missing WebGL2 GPU timer");
        gl.getParameter(ext.GPU_DISJOINT_EXT); // Clear any disjoint flag from startup.
        remaining = count;
        while (remaining || !gl.getQueryParameter(pending.at(-1)[2], gl.QUERY_RESULT_AVAILABLE)) {
            await new Promise(raf);
            if (gl.isContextLost()) throw new Error("Invalid GPU timing");
        }
        if (gl.getParameter(ext.GPU_DISJOINT_EXT)) throw new Error("Disjoint GPU timing");
        return pending.map(([t, n, q]) => {
            const ns = gl.getQueryParameter(q, gl.QUERY_RESULT);
            gl.deleteQuery(q);
            return [t, n, ns];
        });
    };
})();
