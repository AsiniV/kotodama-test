shader_type spatial;

// One grid square per local meter, independent of the room dimensions.
varying vec2 meters;

void vertex() {
	meters = VERTEX.xz;
}

void fragment() {
	vec2 dist = abs(fract(meters + 0.5) - 0.5) / max(fwidth(meters), vec2(0.0001));
	float line = 1.0 - smoothstep(0.25, 1.0, min(dist.x, dist.y));
	ALBEDO = mix(vec3(0.11, 0.23, 0.29), vec3(0.20, 0.36, 0.41), line);
	ROUGHNESS = 0.9;
}
