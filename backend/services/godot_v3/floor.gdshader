shader_type spatial;

// One grid square per local meter, independent of the room dimensions.
uniform bool courtyard = false;
varying vec2 meters;

void vertex() {
	meters = VERTEX.xz;
}

void fragment() {
	vec2 dist = abs(fract(meters + 0.5) - 0.5) / max(fwidth(meters), vec2(0.0001));
	float line = 1.0 - smoothstep(0.25, 1.0, min(dist.x, dist.y));
	vec3 base = vec3(0.11, 0.23, 0.29);
	if (courtyard && meters.x >= 0.0) {
		base = vec3(0.14, 0.29, 0.21);
	}
	ALBEDO = base + vec3(0.09, 0.13, 0.12) * line;
	ROUGHNESS = 0.9;
}
