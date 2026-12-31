// Isolated browser only. Godot 4.3 reads the PCK into memory before mounting it.
// Keep the server, ZIP, transferred bytes and every resource payload intact.
(() => {
    const read = Response.prototype.arrayBuffer;
    Response.prototype.arrayBuffer = async function () {
        const buffer = await read.call(this);
        const index = new DataView(buffer);
        if (buffer.byteLength < 100 || index.getUint32(0) !== 0x47445043) return buffer; // GDPC
        Response.prototype.arrayBuffer = read;
        if (index.getUint32(4, true) !== 2) throw new Error("Expected PCK v2");
        const hash = await crypto.subtle.digest("SHA-256", buffer);
        const resource = "res://scripts/modules/rock.gdshader";
        const count = index.getUint32(96, true);
        let pos = 100;
        for (let n = 0; n < count; n++) {
            const size = index.getUint32(pos, true);
            pos += 4;
            const path = new Uint8Array(buffer, pos, size);
            if (new TextDecoder().decode(path).replace(/\0+$/, "") === resource) {
                // Invalidate only this lookup in the browser's transient PCK directory.
                path[resource.length - 1] = "_".charCodeAt(0);
                window.rockFault = {
                    resource, received_sha256: Array.from(new Uint8Array(hash), x => x.toString(16).padStart(2, "0")).join(""),
                };
                return buffer;
            }
            pos += size + 36; // offset, length, checksum, flags
        }
        throw new Error("Missing rock entry before fault injection");
    };
})();
