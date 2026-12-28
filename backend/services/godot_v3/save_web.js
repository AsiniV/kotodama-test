// Fixed Web preset code. Keys and save contents cross the bridge as strings.
window.KotodamaSave = {
    open(key, flush) {
        try {
            const probe = key + ".probe";
            localStorage.setItem(probe, probe);
            const ok = localStorage.getItem(probe) === probe;
            localStorage.removeItem(probe);
            if (ok) window.addEventListener("pagehide", flush);
            return ok;
        } catch {
            return false;
        }
    },
    read(key) {
        try {
            return localStorage.getItem(key) ?? "";
        } catch {
            return null;
        }
    },
    write(key, value) {
        try {
            localStorage.setItem(key, value);
            return localStorage.getItem(key) === value;
        } catch {
            return false;
        }
    }
};
