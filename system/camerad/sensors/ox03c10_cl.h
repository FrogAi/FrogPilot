#if SENSOR_ID == 2

#define BIT_DEPTH 12
#define BLACK_LVL 64
#define VIGNETTE_RSZ 1.0f

// PWL, straight between each 256 steps
constant float ox03c10_starts[] = {
  0.000000e+00, 1.522899e-05, 3.045797e-05, 6.115414e-05, 1.221297e-04, 1.831052e-04,
  2.447958e-04, 4.897709e-04, 9.798401e-04, 1.960098e-03, 3.920733e-03, 7.842123e-03
};
constant float ox03c10_slopes[] = {
  5.948823e-08, 5.948823e-08, 1.194430e-07, 2.381857e-07, 2.381857e-07, 2.381859e-07,
  9.532085e-07, 1.906883e-06, 3.814232e-06, 7.628930e-06, 1.525832e-05, 3.051711e-05
};

float4 normalize_pv(int4 parsed, float vignette_factor) {
  int4 segment = min(parsed >> 8, 11);  // white from here on
  float4 start = {ox03c10_starts[segment.s0], ox03c10_starts[segment.s1], ox03c10_starts[segment.s2], ox03c10_starts[segment.s3]};
  float4 slope = {ox03c10_slopes[segment.s0], ox03c10_slopes[segment.s1], ox03c10_slopes[segment.s2], ox03c10_slopes[segment.s3]};
  float4 pv = start + slope * convert_float4(parsed & 0xFF);
  return clamp(pv*vignette_factor*256.0, 0.0, 1.0);
}

float3 color_correct(float3 rgb) {
  float3 corrected = rgb.x * (float3)(1.5664815, -0.29808738, -0.03973474);
  corrected += rgb.y * (float3)(-0.48672447, 1.41914433, -0.40295248);
  corrected += rgb.z * (float3)(-0.07975703, -0.12105695, 1.44268722);
  return corrected;
}

float3 apply_gamma(float3 rgb, int expo_time) {
  return -0.507089*exp(-12.54124638*rgb) + 0.9655*powr(rgb, 0.5) - 0.472597*rgb + 0.507089;
}

#endif