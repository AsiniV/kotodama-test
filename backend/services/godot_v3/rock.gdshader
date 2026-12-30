shader_type spatial;

uniform sampler2D rock_map : source_color, repeat_enable, filter_linear_mipmap;
uniform float tiles_per_meter;
uniform float roughness;
uniform float metallic;
varying vec3 world_tile;
varying vec3 world_normal;

void vertex() {
	world_tile = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz * tiles_per_meter;
	// A scaled and then rotated slope needs the inverse transpose, even on Compatibility.
	world_normal = transpose(inverse(mat3(MODEL_MATRIX))) * NORMAL;
}

void fragment() {
	vec3 weights = abs(normalize(world_normal));
	weights *= weights;
	weights *= weights;
	weights /= max(dot(weights, vec3(1.0)), 1e-12);
	// Let the sampler wrap. fract() here would invalidate derivatives along every tile border.
	vec3 along_x = texture(rock_map, world_tile.zy).rgb;
	vec3 along_y = texture(rock_map, world_tile.xz).rgb;
	vec3 along_z = texture(rock_map, world_tile.xy).rgb;
	ALBEDO = along_x * weights.x + along_y * weights.y + along_z * weights.z;
	ROUGHNESS = roughness;
	METALLIC = metallic;
}
