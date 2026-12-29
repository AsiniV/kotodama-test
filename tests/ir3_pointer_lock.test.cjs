// Exercise the fixed Web bridge with a local DOM double. No game or model text is executed.
const assert = require("node:assert/strict");
const test = require("node:test");
const bridge = require.resolve("../backend/services/godot_v3/pointer_lock.js");

function setup(t, request) {
    global.window = new EventTarget();
    global.document = Object.assign(new EventTarget(), {
        hasFocus: () => true,
        pointerLockElement: null,
        querySelector: () => canvas,
        exitPointerLock() { this.pointerLockElement = null; },
    });
    const canvas = {requestPointerLock: t.mock.fn(request)};
    delete require.cache[bridge];
    require(bridge);
    const pointer = window.KotodamaPointer;
    t.after(() => {
        pointer.release();
        delete global.document;
        delete global.window;
    });
    return {canvas, pointer, grant() {
        document.pointerLockElement = canvas;
        document.dispatchEvent(new Event("pointerlockchange"));
    }};
}

test("no auto-lock, no duplicate prompt, no automatic recapture after browser Escape", t => {
    const {pointer, canvas, grant} = setup(t);
    assert.equal(canvas.requestPointerLock.mock.callCount(), 0);
    pointer.request();
    pointer.request();
    assert.equal(pointer.state, "pending");
    grant();
    assert.equal(pointer.state, "locked");
    document.exitPointerLock();
    document.dispatchEvent(new Event("pointerlockchange"));
    assert.equal(pointer.state, "free");
    assert.equal(canvas.requestPointerLock.mock.callCount(), 1);
});

for (const event of ["blur", "pagehide", "visibilitychange", "mode switch"]) {
    test(event + " releases current and late grants", t => {
        const {pointer, grant} = setup(t);
        for (const pending of [true, false]) {
            pointer.request();
            if (!pending) grant();
            if (event === "mode switch") pointer.release();
            else if (event === "visibilitychange") {
                document.hidden = true;
                document.dispatchEvent(new Event(event));
                assert.equal(pointer.state, "blurred");
                document.hidden = false;
            } else window.dispatchEvent(new Event(event));
            if (pending) grant();
            assert.equal(document.pointerLockElement, null);
            assert.equal(pointer.state, "free");
        }
    });
}

test("exception, rejected promise and event-only denial all allow retry", async t => {
    const {pointer, canvas, grant} = setup(t, () => { throw new Error("blocked"); });
    pointer.request();
    assert.equal(pointer.state, "denied");
    canvas.requestPointerLock = () => Promise.reject(new Error("blocked"));
    pointer.request();
    await Promise.resolve();
    assert.equal(pointer.state, "denied");
    canvas.requestPointerLock = () => {};
    pointer.request();
    document.dispatchEvent(new Event("pointerlockerror"));
    assert.equal(pointer.state, "denied");
    pointer.request();
    grant();
    assert.equal(pointer.state, "locked");
});

test("Escape cancels a pending gesture before H08 pause", t => {
    const {pointer, grant} = setup(t);
    const pause = t.mock.fn();
    window.addEventListener("keydown", pause);
    pointer.request();
    window.dispatchEvent(Object.assign(new Event("keydown"), {key: "Escape"}));
    grant();
    assert.equal(pointer.state, "free");
    assert.equal(document.pointerLockElement, null);
    assert.equal(pause.mock.callCount(), 0);
    window.dispatchEvent(Object.assign(new Event("keydown"), {key: "Escape"}));
    assert.equal(pause.mock.callCount(), 1);
});

test("no response times out, a late grant is released", t => {
    const {pointer, grant} = setup(t);
    let expired;
    t.mock.method(global, "setTimeout", callback => { expired = callback; });
    pointer.request();
    expired();
    assert.equal(pointer.state, "denied");
    grant();
    assert.equal(document.pointerLockElement, null);
});
