// Only in the alternate, trusted release page. Never fetch pins from the pack.
function floorSession(engine, pins) {
    // A second Play request in the same document must not start another engine.
    let started;
    return options => started ??= launch(options);

    async function launch(options) {
        try {
            const response = await fetch("floor-" + pins.sha + ".pck", {
                mode: "same-origin", cache: "no-store", redirect: "error", signal: AbortSignal.timeout(10000)
            });
            if (response.status !== 200 || response.headers.has("Content-Encoding") ||
                response.headers.get("Content-Length") !== String(pins.size)) {
                throw new Error("unavailable");
            }
            const data = await response.arrayBuffer();
            const hash = new Uint8Array(await crypto.subtle.digest("SHA-256", data));
            const sha = Array.from(hash, b => b.toString(16).padStart(2, "0")).join("");
            if (data.byteLength !== pins.size || sha !== pins.sha) throw new Error("integrity");
            // MEMFS only. No persistent user:// file, no leftover pack on rollback.
            await engine.preloadFile(data, "/kotodama-floor.pck");
            window.KotodamaFloor = Object.freeze(pins);
        } catch (error) {
            console.warn("Floor pack skipped", error.message);
        }
        return engine.startGame(options);
    }
}
