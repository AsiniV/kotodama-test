shader_type spatial;
render_mode specular_disabled, ambient_light_disabled;

uniform vec4 pigment : source_color;
uniform vec4 yard : source_color;
uniform bool planks = false;
uniform bool grid = false;
uniform bool courtyard = false;
varying vec2 meters;

void vertex() {
	meters = VERTEX.xz;
}

void fragment() {
	vec3 base = pigment.rgb;
	if (planks) {
		// Three boards on a 90 cm tabletop. Keep thin seams out of the distance.
		float seam = abs(fract(meters.y / 0.3) - 0.5);
		float grain = 1.0 - smoothstep(0.03, 0.09, seam);
		base *= 1.0 - 0.28 * grain * (1.0 - smoothstep(0.025, 0.06, fwidth(meters.y)));
	}
	if (grid) {
		if (courtyard && meters.x >= 0.0) {
			base = yard.rgb;
		}
		// One local metre per cell. Fade subpixel detail at the far zoom.
		vec2 footprint = max(fwidth(meters), vec2(0.0001));
		vec2 dist = abs(fract(meters + 0.5) - 0.5) / footprint;
		float line = 1.0 - smoothstep(0.15, 1.0, min(dist.x, dist.y));
		base += 0.065 * line * (1.0 - smoothstep(0.10, 0.25, max(footprint.x, footprint.y)));
	}
	ALBEDO = base;
	EMISSION = base * 0.32;
}

void light() {
	// Two matte tones with a narrow transition on rounded silhouettes.
	float angle = dot(NORMAL, LIGHT);
	float tone = smoothstep(0.0, 0.08, angle) * (0.36 + 0.38 * smoothstep(0.57, 0.62, angle));
	DIFFUSE_LIGHT += tone * LIGHT_COLOR * ATTENUATION / PI;
}
