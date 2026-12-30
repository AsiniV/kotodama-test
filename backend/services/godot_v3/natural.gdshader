shader_type spatial;

// One trusted program for all three surfaces, including UV-less H30 parts.
uniform vec4 low_color : source_color;
uniform vec4 high_color : source_color;
uniform float surface_roughness;
uniform float surface_metallic;
uniform float amount;
uniform float frequency;
uniform int pattern;
uniform vec2 offset;
uniform bool baked;
uniform sampler2D grain_map : repeat_enable, filter_linear_mipmap;
varying vec2 plane;

void vertex() {
	// All supported parts are boxes. Project each flat face in local metres.
	vec3 p = VERTEX * vec3(length(MODEL_MATRIX[0].xyz), length(MODEL_MATRIX[1].xyz), length(MODEL_MATRIX[2].xyz));
	vec3 n = abs(NORMAL);
	plane = n.y > 0.5 ? p.xz : (n.x > 0.5 ? p.zy : p.xy);
}

float cell(vec2 p) {
	vec3 v = fract(p.xyx * vec3(0.1031, 0.1030, 0.0973));
	v += dot(v, v.yzx + 33.33);
	return fract((v.x + v.y) * v.z);
}

float grain(vec2 p) {
	if (baked) {
		return texture(grain_map, p / 8.0).r;
	}
	vec2 i = floor(p) + offset;
	vec2 t = smoothstep(vec2(0.0), vec2(1.0), fract(p));
	return mix(mix(cell(i), cell(i + vec2(1.0, 0.0)), t.x),
	           mix(cell(i + vec2(0.0, 1.0)), cell(i + vec2(1.0)), t.x), t.y);
}

void fragment() {
	vec2 p = plane * frequency;
	float variation;
	float density;
	if (pattern == 0) {
		// Wavy growth bands along the board.
		float warp = grain(p * vec2(1.7, 3.5) + 1.6);
		float rings = sin(32.0 * p.y + 10.0 * warp);
		float fibres = grain(p * vec2(3.0, 29.0));
		variation = 0.60 * rings + 0.8 * (fibres - 0.5);
		density = 6.0;
	} else if (pattern == 1) {
		// Long, closely spaced brush marks.
		float brush = grain(p * vec2(2.0, 24.0));
		variation = brush - 0.5 + 0.5 * sin(7.0 * p.y + 3.0 * p.x);
		density = 6.0;
	} else {
		// Fine speckles, with lighter veins following the low-frequency field.
		float grit = grain(p * 26.0);
		float strata = grain(p * 3.5 + 0.35 * grit);
		float vein = 1.0 - smoothstep(0.0, 0.08, abs(strata - 0.41));
		variation = 0.8 * (grit - 0.5) + 0.6 * (strata - 0.5) + 0.6 * vein - 0.25;
		density = 7.0;
	}
	float fade = 1.0 - smoothstep(0.24, 0.65, max(fwidth(p).x, fwidth(p).y) * density);
	vec3 base = mix(low_color.rgb, high_color.rgb, 0.5 + 0.5 * amount * fade * variation);
	ALBEDO = base;
	// A soft sky fill keeps the brushed finish legible in rooms without reflection probes.
	EMISSION = base * (0.22 + 0.24 * surface_metallic);
	ROUGHNESS = surface_roughness;
	METALLIC = surface_metallic;
}
