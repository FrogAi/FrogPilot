#include "pose.h"

namespace {
#define DIM 18
#define EDIM 18
#define MEDIM 18
typedef void (*Hfun)(double *, double *, double *);
const static double MAHA_THRESH_4 = 7.814727903251177;
const static double MAHA_THRESH_10 = 7.814727903251177;
const static double MAHA_THRESH_13 = 7.814727903251177;
const static double MAHA_THRESH_14 = 7.814727903251177;

/******************************************************************************
 *                      Code generated with SymPy 1.14.0                      *
 *                                                                            *
 *              See http://www.sympy.org/ for more information.               *
 *                                                                            *
 *                         This file is part of 'ekf'                         *
 ******************************************************************************/
void err_fun(double *nom_x, double *delta_x, double *out_2264451499323308342) {
   out_2264451499323308342[0] = delta_x[0] + nom_x[0];
   out_2264451499323308342[1] = delta_x[1] + nom_x[1];
   out_2264451499323308342[2] = delta_x[2] + nom_x[2];
   out_2264451499323308342[3] = delta_x[3] + nom_x[3];
   out_2264451499323308342[4] = delta_x[4] + nom_x[4];
   out_2264451499323308342[5] = delta_x[5] + nom_x[5];
   out_2264451499323308342[6] = delta_x[6] + nom_x[6];
   out_2264451499323308342[7] = delta_x[7] + nom_x[7];
   out_2264451499323308342[8] = delta_x[8] + nom_x[8];
   out_2264451499323308342[9] = delta_x[9] + nom_x[9];
   out_2264451499323308342[10] = delta_x[10] + nom_x[10];
   out_2264451499323308342[11] = delta_x[11] + nom_x[11];
   out_2264451499323308342[12] = delta_x[12] + nom_x[12];
   out_2264451499323308342[13] = delta_x[13] + nom_x[13];
   out_2264451499323308342[14] = delta_x[14] + nom_x[14];
   out_2264451499323308342[15] = delta_x[15] + nom_x[15];
   out_2264451499323308342[16] = delta_x[16] + nom_x[16];
   out_2264451499323308342[17] = delta_x[17] + nom_x[17];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_794307928531242526) {
   out_794307928531242526[0] = -nom_x[0] + true_x[0];
   out_794307928531242526[1] = -nom_x[1] + true_x[1];
   out_794307928531242526[2] = -nom_x[2] + true_x[2];
   out_794307928531242526[3] = -nom_x[3] + true_x[3];
   out_794307928531242526[4] = -nom_x[4] + true_x[4];
   out_794307928531242526[5] = -nom_x[5] + true_x[5];
   out_794307928531242526[6] = -nom_x[6] + true_x[6];
   out_794307928531242526[7] = -nom_x[7] + true_x[7];
   out_794307928531242526[8] = -nom_x[8] + true_x[8];
   out_794307928531242526[9] = -nom_x[9] + true_x[9];
   out_794307928531242526[10] = -nom_x[10] + true_x[10];
   out_794307928531242526[11] = -nom_x[11] + true_x[11];
   out_794307928531242526[12] = -nom_x[12] + true_x[12];
   out_794307928531242526[13] = -nom_x[13] + true_x[13];
   out_794307928531242526[14] = -nom_x[14] + true_x[14];
   out_794307928531242526[15] = -nom_x[15] + true_x[15];
   out_794307928531242526[16] = -nom_x[16] + true_x[16];
   out_794307928531242526[17] = -nom_x[17] + true_x[17];
}
void H_mod_fun(double *state, double *out_8706079115651390263) {
   out_8706079115651390263[0] = 1.0;
   out_8706079115651390263[1] = 0.0;
   out_8706079115651390263[2] = 0.0;
   out_8706079115651390263[3] = 0.0;
   out_8706079115651390263[4] = 0.0;
   out_8706079115651390263[5] = 0.0;
   out_8706079115651390263[6] = 0.0;
   out_8706079115651390263[7] = 0.0;
   out_8706079115651390263[8] = 0.0;
   out_8706079115651390263[9] = 0.0;
   out_8706079115651390263[10] = 0.0;
   out_8706079115651390263[11] = 0.0;
   out_8706079115651390263[12] = 0.0;
   out_8706079115651390263[13] = 0.0;
   out_8706079115651390263[14] = 0.0;
   out_8706079115651390263[15] = 0.0;
   out_8706079115651390263[16] = 0.0;
   out_8706079115651390263[17] = 0.0;
   out_8706079115651390263[18] = 0.0;
   out_8706079115651390263[19] = 1.0;
   out_8706079115651390263[20] = 0.0;
   out_8706079115651390263[21] = 0.0;
   out_8706079115651390263[22] = 0.0;
   out_8706079115651390263[23] = 0.0;
   out_8706079115651390263[24] = 0.0;
   out_8706079115651390263[25] = 0.0;
   out_8706079115651390263[26] = 0.0;
   out_8706079115651390263[27] = 0.0;
   out_8706079115651390263[28] = 0.0;
   out_8706079115651390263[29] = 0.0;
   out_8706079115651390263[30] = 0.0;
   out_8706079115651390263[31] = 0.0;
   out_8706079115651390263[32] = 0.0;
   out_8706079115651390263[33] = 0.0;
   out_8706079115651390263[34] = 0.0;
   out_8706079115651390263[35] = 0.0;
   out_8706079115651390263[36] = 0.0;
   out_8706079115651390263[37] = 0.0;
   out_8706079115651390263[38] = 1.0;
   out_8706079115651390263[39] = 0.0;
   out_8706079115651390263[40] = 0.0;
   out_8706079115651390263[41] = 0.0;
   out_8706079115651390263[42] = 0.0;
   out_8706079115651390263[43] = 0.0;
   out_8706079115651390263[44] = 0.0;
   out_8706079115651390263[45] = 0.0;
   out_8706079115651390263[46] = 0.0;
   out_8706079115651390263[47] = 0.0;
   out_8706079115651390263[48] = 0.0;
   out_8706079115651390263[49] = 0.0;
   out_8706079115651390263[50] = 0.0;
   out_8706079115651390263[51] = 0.0;
   out_8706079115651390263[52] = 0.0;
   out_8706079115651390263[53] = 0.0;
   out_8706079115651390263[54] = 0.0;
   out_8706079115651390263[55] = 0.0;
   out_8706079115651390263[56] = 0.0;
   out_8706079115651390263[57] = 1.0;
   out_8706079115651390263[58] = 0.0;
   out_8706079115651390263[59] = 0.0;
   out_8706079115651390263[60] = 0.0;
   out_8706079115651390263[61] = 0.0;
   out_8706079115651390263[62] = 0.0;
   out_8706079115651390263[63] = 0.0;
   out_8706079115651390263[64] = 0.0;
   out_8706079115651390263[65] = 0.0;
   out_8706079115651390263[66] = 0.0;
   out_8706079115651390263[67] = 0.0;
   out_8706079115651390263[68] = 0.0;
   out_8706079115651390263[69] = 0.0;
   out_8706079115651390263[70] = 0.0;
   out_8706079115651390263[71] = 0.0;
   out_8706079115651390263[72] = 0.0;
   out_8706079115651390263[73] = 0.0;
   out_8706079115651390263[74] = 0.0;
   out_8706079115651390263[75] = 0.0;
   out_8706079115651390263[76] = 1.0;
   out_8706079115651390263[77] = 0.0;
   out_8706079115651390263[78] = 0.0;
   out_8706079115651390263[79] = 0.0;
   out_8706079115651390263[80] = 0.0;
   out_8706079115651390263[81] = 0.0;
   out_8706079115651390263[82] = 0.0;
   out_8706079115651390263[83] = 0.0;
   out_8706079115651390263[84] = 0.0;
   out_8706079115651390263[85] = 0.0;
   out_8706079115651390263[86] = 0.0;
   out_8706079115651390263[87] = 0.0;
   out_8706079115651390263[88] = 0.0;
   out_8706079115651390263[89] = 0.0;
   out_8706079115651390263[90] = 0.0;
   out_8706079115651390263[91] = 0.0;
   out_8706079115651390263[92] = 0.0;
   out_8706079115651390263[93] = 0.0;
   out_8706079115651390263[94] = 0.0;
   out_8706079115651390263[95] = 1.0;
   out_8706079115651390263[96] = 0.0;
   out_8706079115651390263[97] = 0.0;
   out_8706079115651390263[98] = 0.0;
   out_8706079115651390263[99] = 0.0;
   out_8706079115651390263[100] = 0.0;
   out_8706079115651390263[101] = 0.0;
   out_8706079115651390263[102] = 0.0;
   out_8706079115651390263[103] = 0.0;
   out_8706079115651390263[104] = 0.0;
   out_8706079115651390263[105] = 0.0;
   out_8706079115651390263[106] = 0.0;
   out_8706079115651390263[107] = 0.0;
   out_8706079115651390263[108] = 0.0;
   out_8706079115651390263[109] = 0.0;
   out_8706079115651390263[110] = 0.0;
   out_8706079115651390263[111] = 0.0;
   out_8706079115651390263[112] = 0.0;
   out_8706079115651390263[113] = 0.0;
   out_8706079115651390263[114] = 1.0;
   out_8706079115651390263[115] = 0.0;
   out_8706079115651390263[116] = 0.0;
   out_8706079115651390263[117] = 0.0;
   out_8706079115651390263[118] = 0.0;
   out_8706079115651390263[119] = 0.0;
   out_8706079115651390263[120] = 0.0;
   out_8706079115651390263[121] = 0.0;
   out_8706079115651390263[122] = 0.0;
   out_8706079115651390263[123] = 0.0;
   out_8706079115651390263[124] = 0.0;
   out_8706079115651390263[125] = 0.0;
   out_8706079115651390263[126] = 0.0;
   out_8706079115651390263[127] = 0.0;
   out_8706079115651390263[128] = 0.0;
   out_8706079115651390263[129] = 0.0;
   out_8706079115651390263[130] = 0.0;
   out_8706079115651390263[131] = 0.0;
   out_8706079115651390263[132] = 0.0;
   out_8706079115651390263[133] = 1.0;
   out_8706079115651390263[134] = 0.0;
   out_8706079115651390263[135] = 0.0;
   out_8706079115651390263[136] = 0.0;
   out_8706079115651390263[137] = 0.0;
   out_8706079115651390263[138] = 0.0;
   out_8706079115651390263[139] = 0.0;
   out_8706079115651390263[140] = 0.0;
   out_8706079115651390263[141] = 0.0;
   out_8706079115651390263[142] = 0.0;
   out_8706079115651390263[143] = 0.0;
   out_8706079115651390263[144] = 0.0;
   out_8706079115651390263[145] = 0.0;
   out_8706079115651390263[146] = 0.0;
   out_8706079115651390263[147] = 0.0;
   out_8706079115651390263[148] = 0.0;
   out_8706079115651390263[149] = 0.0;
   out_8706079115651390263[150] = 0.0;
   out_8706079115651390263[151] = 0.0;
   out_8706079115651390263[152] = 1.0;
   out_8706079115651390263[153] = 0.0;
   out_8706079115651390263[154] = 0.0;
   out_8706079115651390263[155] = 0.0;
   out_8706079115651390263[156] = 0.0;
   out_8706079115651390263[157] = 0.0;
   out_8706079115651390263[158] = 0.0;
   out_8706079115651390263[159] = 0.0;
   out_8706079115651390263[160] = 0.0;
   out_8706079115651390263[161] = 0.0;
   out_8706079115651390263[162] = 0.0;
   out_8706079115651390263[163] = 0.0;
   out_8706079115651390263[164] = 0.0;
   out_8706079115651390263[165] = 0.0;
   out_8706079115651390263[166] = 0.0;
   out_8706079115651390263[167] = 0.0;
   out_8706079115651390263[168] = 0.0;
   out_8706079115651390263[169] = 0.0;
   out_8706079115651390263[170] = 0.0;
   out_8706079115651390263[171] = 1.0;
   out_8706079115651390263[172] = 0.0;
   out_8706079115651390263[173] = 0.0;
   out_8706079115651390263[174] = 0.0;
   out_8706079115651390263[175] = 0.0;
   out_8706079115651390263[176] = 0.0;
   out_8706079115651390263[177] = 0.0;
   out_8706079115651390263[178] = 0.0;
   out_8706079115651390263[179] = 0.0;
   out_8706079115651390263[180] = 0.0;
   out_8706079115651390263[181] = 0.0;
   out_8706079115651390263[182] = 0.0;
   out_8706079115651390263[183] = 0.0;
   out_8706079115651390263[184] = 0.0;
   out_8706079115651390263[185] = 0.0;
   out_8706079115651390263[186] = 0.0;
   out_8706079115651390263[187] = 0.0;
   out_8706079115651390263[188] = 0.0;
   out_8706079115651390263[189] = 0.0;
   out_8706079115651390263[190] = 1.0;
   out_8706079115651390263[191] = 0.0;
   out_8706079115651390263[192] = 0.0;
   out_8706079115651390263[193] = 0.0;
   out_8706079115651390263[194] = 0.0;
   out_8706079115651390263[195] = 0.0;
   out_8706079115651390263[196] = 0.0;
   out_8706079115651390263[197] = 0.0;
   out_8706079115651390263[198] = 0.0;
   out_8706079115651390263[199] = 0.0;
   out_8706079115651390263[200] = 0.0;
   out_8706079115651390263[201] = 0.0;
   out_8706079115651390263[202] = 0.0;
   out_8706079115651390263[203] = 0.0;
   out_8706079115651390263[204] = 0.0;
   out_8706079115651390263[205] = 0.0;
   out_8706079115651390263[206] = 0.0;
   out_8706079115651390263[207] = 0.0;
   out_8706079115651390263[208] = 0.0;
   out_8706079115651390263[209] = 1.0;
   out_8706079115651390263[210] = 0.0;
   out_8706079115651390263[211] = 0.0;
   out_8706079115651390263[212] = 0.0;
   out_8706079115651390263[213] = 0.0;
   out_8706079115651390263[214] = 0.0;
   out_8706079115651390263[215] = 0.0;
   out_8706079115651390263[216] = 0.0;
   out_8706079115651390263[217] = 0.0;
   out_8706079115651390263[218] = 0.0;
   out_8706079115651390263[219] = 0.0;
   out_8706079115651390263[220] = 0.0;
   out_8706079115651390263[221] = 0.0;
   out_8706079115651390263[222] = 0.0;
   out_8706079115651390263[223] = 0.0;
   out_8706079115651390263[224] = 0.0;
   out_8706079115651390263[225] = 0.0;
   out_8706079115651390263[226] = 0.0;
   out_8706079115651390263[227] = 0.0;
   out_8706079115651390263[228] = 1.0;
   out_8706079115651390263[229] = 0.0;
   out_8706079115651390263[230] = 0.0;
   out_8706079115651390263[231] = 0.0;
   out_8706079115651390263[232] = 0.0;
   out_8706079115651390263[233] = 0.0;
   out_8706079115651390263[234] = 0.0;
   out_8706079115651390263[235] = 0.0;
   out_8706079115651390263[236] = 0.0;
   out_8706079115651390263[237] = 0.0;
   out_8706079115651390263[238] = 0.0;
   out_8706079115651390263[239] = 0.0;
   out_8706079115651390263[240] = 0.0;
   out_8706079115651390263[241] = 0.0;
   out_8706079115651390263[242] = 0.0;
   out_8706079115651390263[243] = 0.0;
   out_8706079115651390263[244] = 0.0;
   out_8706079115651390263[245] = 0.0;
   out_8706079115651390263[246] = 0.0;
   out_8706079115651390263[247] = 1.0;
   out_8706079115651390263[248] = 0.0;
   out_8706079115651390263[249] = 0.0;
   out_8706079115651390263[250] = 0.0;
   out_8706079115651390263[251] = 0.0;
   out_8706079115651390263[252] = 0.0;
   out_8706079115651390263[253] = 0.0;
   out_8706079115651390263[254] = 0.0;
   out_8706079115651390263[255] = 0.0;
   out_8706079115651390263[256] = 0.0;
   out_8706079115651390263[257] = 0.0;
   out_8706079115651390263[258] = 0.0;
   out_8706079115651390263[259] = 0.0;
   out_8706079115651390263[260] = 0.0;
   out_8706079115651390263[261] = 0.0;
   out_8706079115651390263[262] = 0.0;
   out_8706079115651390263[263] = 0.0;
   out_8706079115651390263[264] = 0.0;
   out_8706079115651390263[265] = 0.0;
   out_8706079115651390263[266] = 1.0;
   out_8706079115651390263[267] = 0.0;
   out_8706079115651390263[268] = 0.0;
   out_8706079115651390263[269] = 0.0;
   out_8706079115651390263[270] = 0.0;
   out_8706079115651390263[271] = 0.0;
   out_8706079115651390263[272] = 0.0;
   out_8706079115651390263[273] = 0.0;
   out_8706079115651390263[274] = 0.0;
   out_8706079115651390263[275] = 0.0;
   out_8706079115651390263[276] = 0.0;
   out_8706079115651390263[277] = 0.0;
   out_8706079115651390263[278] = 0.0;
   out_8706079115651390263[279] = 0.0;
   out_8706079115651390263[280] = 0.0;
   out_8706079115651390263[281] = 0.0;
   out_8706079115651390263[282] = 0.0;
   out_8706079115651390263[283] = 0.0;
   out_8706079115651390263[284] = 0.0;
   out_8706079115651390263[285] = 1.0;
   out_8706079115651390263[286] = 0.0;
   out_8706079115651390263[287] = 0.0;
   out_8706079115651390263[288] = 0.0;
   out_8706079115651390263[289] = 0.0;
   out_8706079115651390263[290] = 0.0;
   out_8706079115651390263[291] = 0.0;
   out_8706079115651390263[292] = 0.0;
   out_8706079115651390263[293] = 0.0;
   out_8706079115651390263[294] = 0.0;
   out_8706079115651390263[295] = 0.0;
   out_8706079115651390263[296] = 0.0;
   out_8706079115651390263[297] = 0.0;
   out_8706079115651390263[298] = 0.0;
   out_8706079115651390263[299] = 0.0;
   out_8706079115651390263[300] = 0.0;
   out_8706079115651390263[301] = 0.0;
   out_8706079115651390263[302] = 0.0;
   out_8706079115651390263[303] = 0.0;
   out_8706079115651390263[304] = 1.0;
   out_8706079115651390263[305] = 0.0;
   out_8706079115651390263[306] = 0.0;
   out_8706079115651390263[307] = 0.0;
   out_8706079115651390263[308] = 0.0;
   out_8706079115651390263[309] = 0.0;
   out_8706079115651390263[310] = 0.0;
   out_8706079115651390263[311] = 0.0;
   out_8706079115651390263[312] = 0.0;
   out_8706079115651390263[313] = 0.0;
   out_8706079115651390263[314] = 0.0;
   out_8706079115651390263[315] = 0.0;
   out_8706079115651390263[316] = 0.0;
   out_8706079115651390263[317] = 0.0;
   out_8706079115651390263[318] = 0.0;
   out_8706079115651390263[319] = 0.0;
   out_8706079115651390263[320] = 0.0;
   out_8706079115651390263[321] = 0.0;
   out_8706079115651390263[322] = 0.0;
   out_8706079115651390263[323] = 1.0;
}
void f_fun(double *state, double dt, double *out_2271721156664641205) {
   out_2271721156664641205[0] = atan2((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), -(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]));
   out_2271721156664641205[1] = asin(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]));
   out_2271721156664641205[2] = atan2(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), -(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]));
   out_2271721156664641205[3] = dt*state[12] + state[3];
   out_2271721156664641205[4] = dt*state[13] + state[4];
   out_2271721156664641205[5] = dt*state[14] + state[5];
   out_2271721156664641205[6] = state[6];
   out_2271721156664641205[7] = state[7];
   out_2271721156664641205[8] = state[8];
   out_2271721156664641205[9] = state[9];
   out_2271721156664641205[10] = state[10];
   out_2271721156664641205[11] = state[11];
   out_2271721156664641205[12] = state[12];
   out_2271721156664641205[13] = state[13];
   out_2271721156664641205[14] = state[14];
   out_2271721156664641205[15] = state[15];
   out_2271721156664641205[16] = state[16];
   out_2271721156664641205[17] = state[17];
}
void F_fun(double *state, double dt, double *out_6353241162681593562) {
   out_6353241162681593562[0] = ((-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*cos(state[0])*cos(state[1]) - sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*cos(state[0])*cos(state[1]) - sin(dt*state[6])*sin(state[0])*cos(dt*state[7])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_6353241162681593562[1] = ((-sin(dt*state[6])*sin(dt*state[8]) - sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*cos(state[1]) - (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*sin(state[1]) - sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(state[0]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*sin(state[1]) + (-sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) + sin(dt*state[8])*cos(dt*state[6]))*cos(state[1]) - sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(state[0]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_6353241162681593562[2] = 0;
   out_6353241162681593562[3] = 0;
   out_6353241162681593562[4] = 0;
   out_6353241162681593562[5] = 0;
   out_6353241162681593562[6] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(dt*cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) - dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_6353241162681593562[7] = (-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[6])*sin(dt*state[7])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[6])*sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) - dt*sin(dt*state[6])*sin(state[1])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + (-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))*(-dt*sin(dt*state[7])*cos(dt*state[6])*cos(state[0])*cos(state[1]) + dt*sin(dt*state[8])*sin(state[0])*cos(dt*state[6])*cos(dt*state[7])*cos(state[1]) - dt*sin(state[1])*cos(dt*state[6])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_6353241162681593562[8] = ((dt*sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + dt*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (dt*sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]))*(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2)) + ((dt*sin(dt*state[6])*sin(dt*state[8]) + dt*sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (-dt*sin(dt*state[6])*cos(dt*state[8]) + dt*sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]))*(-(sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) + (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) - sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/(pow(-(sin(dt*state[6])*sin(dt*state[8]) + sin(dt*state[7])*cos(dt*state[6])*cos(dt*state[8]))*sin(state[1]) + (-sin(dt*state[6])*cos(dt*state[8]) + sin(dt*state[7])*sin(dt*state[8])*cos(dt*state[6]))*sin(state[0])*cos(state[1]) + cos(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2) + pow((sin(dt*state[6])*sin(dt*state[7])*sin(dt*state[8]) + cos(dt*state[6])*cos(dt*state[8]))*sin(state[0])*cos(state[1]) - (sin(dt*state[6])*sin(dt*state[7])*cos(dt*state[8]) - sin(dt*state[8])*cos(dt*state[6]))*sin(state[1]) + sin(dt*state[6])*cos(dt*state[7])*cos(state[0])*cos(state[1]), 2));
   out_6353241162681593562[9] = 0;
   out_6353241162681593562[10] = 0;
   out_6353241162681593562[11] = 0;
   out_6353241162681593562[12] = 0;
   out_6353241162681593562[13] = 0;
   out_6353241162681593562[14] = 0;
   out_6353241162681593562[15] = 0;
   out_6353241162681593562[16] = 0;
   out_6353241162681593562[17] = 0;
   out_6353241162681593562[18] = (-sin(dt*state[7])*sin(state[0])*cos(state[1]) - sin(dt*state[8])*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_6353241162681593562[19] = (-sin(dt*state[7])*sin(state[1])*cos(state[0]) + sin(dt*state[8])*sin(state[0])*sin(state[1])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_6353241162681593562[20] = 0;
   out_6353241162681593562[21] = 0;
   out_6353241162681593562[22] = 0;
   out_6353241162681593562[23] = 0;
   out_6353241162681593562[24] = 0;
   out_6353241162681593562[25] = (dt*sin(dt*state[7])*sin(dt*state[8])*sin(state[0])*cos(state[1]) - dt*sin(dt*state[7])*sin(state[1])*cos(dt*state[8]) + dt*cos(dt*state[7])*cos(state[0])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_6353241162681593562[26] = (-dt*sin(dt*state[8])*sin(state[1])*cos(dt*state[7]) - dt*sin(state[0])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/sqrt(1 - pow(sin(dt*state[7])*cos(state[0])*cos(state[1]) - sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1]) + sin(state[1])*cos(dt*state[7])*cos(dt*state[8]), 2));
   out_6353241162681593562[27] = 0;
   out_6353241162681593562[28] = 0;
   out_6353241162681593562[29] = 0;
   out_6353241162681593562[30] = 0;
   out_6353241162681593562[31] = 0;
   out_6353241162681593562[32] = 0;
   out_6353241162681593562[33] = 0;
   out_6353241162681593562[34] = 0;
   out_6353241162681593562[35] = 0;
   out_6353241162681593562[36] = ((sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_6353241162681593562[37] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-sin(dt*state[7])*sin(state[2])*cos(state[0])*cos(state[1]) + sin(dt*state[8])*sin(state[0])*sin(state[2])*cos(dt*state[7])*cos(state[1]) - sin(state[1])*sin(state[2])*cos(dt*state[7])*cos(dt*state[8]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(-sin(dt*state[7])*cos(state[0])*cos(state[1])*cos(state[2]) + sin(dt*state[8])*sin(state[0])*cos(dt*state[7])*cos(state[1])*cos(state[2]) - sin(state[1])*cos(dt*state[7])*cos(dt*state[8])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_6353241162681593562[38] = ((-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (-sin(state[0])*sin(state[1])*sin(state[2]) - cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_6353241162681593562[39] = 0;
   out_6353241162681593562[40] = 0;
   out_6353241162681593562[41] = 0;
   out_6353241162681593562[42] = 0;
   out_6353241162681593562[43] = (-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))*(dt*(sin(state[0])*cos(state[2]) - sin(state[1])*sin(state[2])*cos(state[0]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*sin(state[2])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + ((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))*(dt*(-sin(state[0])*sin(state[2]) - sin(state[1])*cos(state[0])*cos(state[2]))*cos(dt*state[7]) - dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[7])*sin(dt*state[8]) - dt*sin(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_6353241162681593562[44] = (dt*(sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*sin(state[2])*cos(dt*state[7])*cos(state[1]))*(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2)) + (dt*(sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*cos(dt*state[7])*cos(dt*state[8]) - dt*sin(dt*state[8])*cos(dt*state[7])*cos(state[1])*cos(state[2]))*((-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) - (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) - sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]))/(pow(-(sin(state[0])*sin(state[2]) + sin(state[1])*cos(state[0])*cos(state[2]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*cos(state[2]) - sin(state[2])*cos(state[0]))*sin(dt*state[8])*cos(dt*state[7]) + cos(dt*state[7])*cos(dt*state[8])*cos(state[1])*cos(state[2]), 2) + pow(-(-sin(state[0])*cos(state[2]) + sin(state[1])*sin(state[2])*cos(state[0]))*sin(dt*state[7]) + (sin(state[0])*sin(state[1])*sin(state[2]) + cos(state[0])*cos(state[2]))*sin(dt*state[8])*cos(dt*state[7]) + sin(state[2])*cos(dt*state[7])*cos(dt*state[8])*cos(state[1]), 2));
   out_6353241162681593562[45] = 0;
   out_6353241162681593562[46] = 0;
   out_6353241162681593562[47] = 0;
   out_6353241162681593562[48] = 0;
   out_6353241162681593562[49] = 0;
   out_6353241162681593562[50] = 0;
   out_6353241162681593562[51] = 0;
   out_6353241162681593562[52] = 0;
   out_6353241162681593562[53] = 0;
   out_6353241162681593562[54] = 0;
   out_6353241162681593562[55] = 0;
   out_6353241162681593562[56] = 0;
   out_6353241162681593562[57] = 1;
   out_6353241162681593562[58] = 0;
   out_6353241162681593562[59] = 0;
   out_6353241162681593562[60] = 0;
   out_6353241162681593562[61] = 0;
   out_6353241162681593562[62] = 0;
   out_6353241162681593562[63] = 0;
   out_6353241162681593562[64] = 0;
   out_6353241162681593562[65] = 0;
   out_6353241162681593562[66] = dt;
   out_6353241162681593562[67] = 0;
   out_6353241162681593562[68] = 0;
   out_6353241162681593562[69] = 0;
   out_6353241162681593562[70] = 0;
   out_6353241162681593562[71] = 0;
   out_6353241162681593562[72] = 0;
   out_6353241162681593562[73] = 0;
   out_6353241162681593562[74] = 0;
   out_6353241162681593562[75] = 0;
   out_6353241162681593562[76] = 1;
   out_6353241162681593562[77] = 0;
   out_6353241162681593562[78] = 0;
   out_6353241162681593562[79] = 0;
   out_6353241162681593562[80] = 0;
   out_6353241162681593562[81] = 0;
   out_6353241162681593562[82] = 0;
   out_6353241162681593562[83] = 0;
   out_6353241162681593562[84] = 0;
   out_6353241162681593562[85] = dt;
   out_6353241162681593562[86] = 0;
   out_6353241162681593562[87] = 0;
   out_6353241162681593562[88] = 0;
   out_6353241162681593562[89] = 0;
   out_6353241162681593562[90] = 0;
   out_6353241162681593562[91] = 0;
   out_6353241162681593562[92] = 0;
   out_6353241162681593562[93] = 0;
   out_6353241162681593562[94] = 0;
   out_6353241162681593562[95] = 1;
   out_6353241162681593562[96] = 0;
   out_6353241162681593562[97] = 0;
   out_6353241162681593562[98] = 0;
   out_6353241162681593562[99] = 0;
   out_6353241162681593562[100] = 0;
   out_6353241162681593562[101] = 0;
   out_6353241162681593562[102] = 0;
   out_6353241162681593562[103] = 0;
   out_6353241162681593562[104] = dt;
   out_6353241162681593562[105] = 0;
   out_6353241162681593562[106] = 0;
   out_6353241162681593562[107] = 0;
   out_6353241162681593562[108] = 0;
   out_6353241162681593562[109] = 0;
   out_6353241162681593562[110] = 0;
   out_6353241162681593562[111] = 0;
   out_6353241162681593562[112] = 0;
   out_6353241162681593562[113] = 0;
   out_6353241162681593562[114] = 1;
   out_6353241162681593562[115] = 0;
   out_6353241162681593562[116] = 0;
   out_6353241162681593562[117] = 0;
   out_6353241162681593562[118] = 0;
   out_6353241162681593562[119] = 0;
   out_6353241162681593562[120] = 0;
   out_6353241162681593562[121] = 0;
   out_6353241162681593562[122] = 0;
   out_6353241162681593562[123] = 0;
   out_6353241162681593562[124] = 0;
   out_6353241162681593562[125] = 0;
   out_6353241162681593562[126] = 0;
   out_6353241162681593562[127] = 0;
   out_6353241162681593562[128] = 0;
   out_6353241162681593562[129] = 0;
   out_6353241162681593562[130] = 0;
   out_6353241162681593562[131] = 0;
   out_6353241162681593562[132] = 0;
   out_6353241162681593562[133] = 1;
   out_6353241162681593562[134] = 0;
   out_6353241162681593562[135] = 0;
   out_6353241162681593562[136] = 0;
   out_6353241162681593562[137] = 0;
   out_6353241162681593562[138] = 0;
   out_6353241162681593562[139] = 0;
   out_6353241162681593562[140] = 0;
   out_6353241162681593562[141] = 0;
   out_6353241162681593562[142] = 0;
   out_6353241162681593562[143] = 0;
   out_6353241162681593562[144] = 0;
   out_6353241162681593562[145] = 0;
   out_6353241162681593562[146] = 0;
   out_6353241162681593562[147] = 0;
   out_6353241162681593562[148] = 0;
   out_6353241162681593562[149] = 0;
   out_6353241162681593562[150] = 0;
   out_6353241162681593562[151] = 0;
   out_6353241162681593562[152] = 1;
   out_6353241162681593562[153] = 0;
   out_6353241162681593562[154] = 0;
   out_6353241162681593562[155] = 0;
   out_6353241162681593562[156] = 0;
   out_6353241162681593562[157] = 0;
   out_6353241162681593562[158] = 0;
   out_6353241162681593562[159] = 0;
   out_6353241162681593562[160] = 0;
   out_6353241162681593562[161] = 0;
   out_6353241162681593562[162] = 0;
   out_6353241162681593562[163] = 0;
   out_6353241162681593562[164] = 0;
   out_6353241162681593562[165] = 0;
   out_6353241162681593562[166] = 0;
   out_6353241162681593562[167] = 0;
   out_6353241162681593562[168] = 0;
   out_6353241162681593562[169] = 0;
   out_6353241162681593562[170] = 0;
   out_6353241162681593562[171] = 1;
   out_6353241162681593562[172] = 0;
   out_6353241162681593562[173] = 0;
   out_6353241162681593562[174] = 0;
   out_6353241162681593562[175] = 0;
   out_6353241162681593562[176] = 0;
   out_6353241162681593562[177] = 0;
   out_6353241162681593562[178] = 0;
   out_6353241162681593562[179] = 0;
   out_6353241162681593562[180] = 0;
   out_6353241162681593562[181] = 0;
   out_6353241162681593562[182] = 0;
   out_6353241162681593562[183] = 0;
   out_6353241162681593562[184] = 0;
   out_6353241162681593562[185] = 0;
   out_6353241162681593562[186] = 0;
   out_6353241162681593562[187] = 0;
   out_6353241162681593562[188] = 0;
   out_6353241162681593562[189] = 0;
   out_6353241162681593562[190] = 1;
   out_6353241162681593562[191] = 0;
   out_6353241162681593562[192] = 0;
   out_6353241162681593562[193] = 0;
   out_6353241162681593562[194] = 0;
   out_6353241162681593562[195] = 0;
   out_6353241162681593562[196] = 0;
   out_6353241162681593562[197] = 0;
   out_6353241162681593562[198] = 0;
   out_6353241162681593562[199] = 0;
   out_6353241162681593562[200] = 0;
   out_6353241162681593562[201] = 0;
   out_6353241162681593562[202] = 0;
   out_6353241162681593562[203] = 0;
   out_6353241162681593562[204] = 0;
   out_6353241162681593562[205] = 0;
   out_6353241162681593562[206] = 0;
   out_6353241162681593562[207] = 0;
   out_6353241162681593562[208] = 0;
   out_6353241162681593562[209] = 1;
   out_6353241162681593562[210] = 0;
   out_6353241162681593562[211] = 0;
   out_6353241162681593562[212] = 0;
   out_6353241162681593562[213] = 0;
   out_6353241162681593562[214] = 0;
   out_6353241162681593562[215] = 0;
   out_6353241162681593562[216] = 0;
   out_6353241162681593562[217] = 0;
   out_6353241162681593562[218] = 0;
   out_6353241162681593562[219] = 0;
   out_6353241162681593562[220] = 0;
   out_6353241162681593562[221] = 0;
   out_6353241162681593562[222] = 0;
   out_6353241162681593562[223] = 0;
   out_6353241162681593562[224] = 0;
   out_6353241162681593562[225] = 0;
   out_6353241162681593562[226] = 0;
   out_6353241162681593562[227] = 0;
   out_6353241162681593562[228] = 1;
   out_6353241162681593562[229] = 0;
   out_6353241162681593562[230] = 0;
   out_6353241162681593562[231] = 0;
   out_6353241162681593562[232] = 0;
   out_6353241162681593562[233] = 0;
   out_6353241162681593562[234] = 0;
   out_6353241162681593562[235] = 0;
   out_6353241162681593562[236] = 0;
   out_6353241162681593562[237] = 0;
   out_6353241162681593562[238] = 0;
   out_6353241162681593562[239] = 0;
   out_6353241162681593562[240] = 0;
   out_6353241162681593562[241] = 0;
   out_6353241162681593562[242] = 0;
   out_6353241162681593562[243] = 0;
   out_6353241162681593562[244] = 0;
   out_6353241162681593562[245] = 0;
   out_6353241162681593562[246] = 0;
   out_6353241162681593562[247] = 1;
   out_6353241162681593562[248] = 0;
   out_6353241162681593562[249] = 0;
   out_6353241162681593562[250] = 0;
   out_6353241162681593562[251] = 0;
   out_6353241162681593562[252] = 0;
   out_6353241162681593562[253] = 0;
   out_6353241162681593562[254] = 0;
   out_6353241162681593562[255] = 0;
   out_6353241162681593562[256] = 0;
   out_6353241162681593562[257] = 0;
   out_6353241162681593562[258] = 0;
   out_6353241162681593562[259] = 0;
   out_6353241162681593562[260] = 0;
   out_6353241162681593562[261] = 0;
   out_6353241162681593562[262] = 0;
   out_6353241162681593562[263] = 0;
   out_6353241162681593562[264] = 0;
   out_6353241162681593562[265] = 0;
   out_6353241162681593562[266] = 1;
   out_6353241162681593562[267] = 0;
   out_6353241162681593562[268] = 0;
   out_6353241162681593562[269] = 0;
   out_6353241162681593562[270] = 0;
   out_6353241162681593562[271] = 0;
   out_6353241162681593562[272] = 0;
   out_6353241162681593562[273] = 0;
   out_6353241162681593562[274] = 0;
   out_6353241162681593562[275] = 0;
   out_6353241162681593562[276] = 0;
   out_6353241162681593562[277] = 0;
   out_6353241162681593562[278] = 0;
   out_6353241162681593562[279] = 0;
   out_6353241162681593562[280] = 0;
   out_6353241162681593562[281] = 0;
   out_6353241162681593562[282] = 0;
   out_6353241162681593562[283] = 0;
   out_6353241162681593562[284] = 0;
   out_6353241162681593562[285] = 1;
   out_6353241162681593562[286] = 0;
   out_6353241162681593562[287] = 0;
   out_6353241162681593562[288] = 0;
   out_6353241162681593562[289] = 0;
   out_6353241162681593562[290] = 0;
   out_6353241162681593562[291] = 0;
   out_6353241162681593562[292] = 0;
   out_6353241162681593562[293] = 0;
   out_6353241162681593562[294] = 0;
   out_6353241162681593562[295] = 0;
   out_6353241162681593562[296] = 0;
   out_6353241162681593562[297] = 0;
   out_6353241162681593562[298] = 0;
   out_6353241162681593562[299] = 0;
   out_6353241162681593562[300] = 0;
   out_6353241162681593562[301] = 0;
   out_6353241162681593562[302] = 0;
   out_6353241162681593562[303] = 0;
   out_6353241162681593562[304] = 1;
   out_6353241162681593562[305] = 0;
   out_6353241162681593562[306] = 0;
   out_6353241162681593562[307] = 0;
   out_6353241162681593562[308] = 0;
   out_6353241162681593562[309] = 0;
   out_6353241162681593562[310] = 0;
   out_6353241162681593562[311] = 0;
   out_6353241162681593562[312] = 0;
   out_6353241162681593562[313] = 0;
   out_6353241162681593562[314] = 0;
   out_6353241162681593562[315] = 0;
   out_6353241162681593562[316] = 0;
   out_6353241162681593562[317] = 0;
   out_6353241162681593562[318] = 0;
   out_6353241162681593562[319] = 0;
   out_6353241162681593562[320] = 0;
   out_6353241162681593562[321] = 0;
   out_6353241162681593562[322] = 0;
   out_6353241162681593562[323] = 1;
}
void h_4(double *state, double *unused, double *out_3670925481762958741) {
   out_3670925481762958741[0] = state[6] + state[9];
   out_3670925481762958741[1] = state[7] + state[10];
   out_3670925481762958741[2] = state[8] + state[11];
}
void H_4(double *state, double *unused, double *out_5968857748214253781) {
   out_5968857748214253781[0] = 0;
   out_5968857748214253781[1] = 0;
   out_5968857748214253781[2] = 0;
   out_5968857748214253781[3] = 0;
   out_5968857748214253781[4] = 0;
   out_5968857748214253781[5] = 0;
   out_5968857748214253781[6] = 1;
   out_5968857748214253781[7] = 0;
   out_5968857748214253781[8] = 0;
   out_5968857748214253781[9] = 1;
   out_5968857748214253781[10] = 0;
   out_5968857748214253781[11] = 0;
   out_5968857748214253781[12] = 0;
   out_5968857748214253781[13] = 0;
   out_5968857748214253781[14] = 0;
   out_5968857748214253781[15] = 0;
   out_5968857748214253781[16] = 0;
   out_5968857748214253781[17] = 0;
   out_5968857748214253781[18] = 0;
   out_5968857748214253781[19] = 0;
   out_5968857748214253781[20] = 0;
   out_5968857748214253781[21] = 0;
   out_5968857748214253781[22] = 0;
   out_5968857748214253781[23] = 0;
   out_5968857748214253781[24] = 0;
   out_5968857748214253781[25] = 1;
   out_5968857748214253781[26] = 0;
   out_5968857748214253781[27] = 0;
   out_5968857748214253781[28] = 1;
   out_5968857748214253781[29] = 0;
   out_5968857748214253781[30] = 0;
   out_5968857748214253781[31] = 0;
   out_5968857748214253781[32] = 0;
   out_5968857748214253781[33] = 0;
   out_5968857748214253781[34] = 0;
   out_5968857748214253781[35] = 0;
   out_5968857748214253781[36] = 0;
   out_5968857748214253781[37] = 0;
   out_5968857748214253781[38] = 0;
   out_5968857748214253781[39] = 0;
   out_5968857748214253781[40] = 0;
   out_5968857748214253781[41] = 0;
   out_5968857748214253781[42] = 0;
   out_5968857748214253781[43] = 0;
   out_5968857748214253781[44] = 1;
   out_5968857748214253781[45] = 0;
   out_5968857748214253781[46] = 0;
   out_5968857748214253781[47] = 1;
   out_5968857748214253781[48] = 0;
   out_5968857748214253781[49] = 0;
   out_5968857748214253781[50] = 0;
   out_5968857748214253781[51] = 0;
   out_5968857748214253781[52] = 0;
   out_5968857748214253781[53] = 0;
}
void h_10(double *state, double *unused, double *out_3138968732099247931) {
   out_3138968732099247931[0] = 9.8100000000000005*sin(state[1]) - state[4]*state[8] + state[5]*state[7] + state[12] + state[15];
   out_3138968732099247931[1] = -9.8100000000000005*sin(state[0])*cos(state[1]) + state[3]*state[8] - state[5]*state[6] + state[13] + state[16];
   out_3138968732099247931[2] = -9.8100000000000005*cos(state[0])*cos(state[1]) - state[3]*state[7] + state[4]*state[6] + state[14] + state[17];
}
void H_10(double *state, double *unused, double *out_2023089790930380716) {
   out_2023089790930380716[0] = 0;
   out_2023089790930380716[1] = 9.8100000000000005*cos(state[1]);
   out_2023089790930380716[2] = 0;
   out_2023089790930380716[3] = 0;
   out_2023089790930380716[4] = -state[8];
   out_2023089790930380716[5] = state[7];
   out_2023089790930380716[6] = 0;
   out_2023089790930380716[7] = state[5];
   out_2023089790930380716[8] = -state[4];
   out_2023089790930380716[9] = 0;
   out_2023089790930380716[10] = 0;
   out_2023089790930380716[11] = 0;
   out_2023089790930380716[12] = 1;
   out_2023089790930380716[13] = 0;
   out_2023089790930380716[14] = 0;
   out_2023089790930380716[15] = 1;
   out_2023089790930380716[16] = 0;
   out_2023089790930380716[17] = 0;
   out_2023089790930380716[18] = -9.8100000000000005*cos(state[0])*cos(state[1]);
   out_2023089790930380716[19] = 9.8100000000000005*sin(state[0])*sin(state[1]);
   out_2023089790930380716[20] = 0;
   out_2023089790930380716[21] = state[8];
   out_2023089790930380716[22] = 0;
   out_2023089790930380716[23] = -state[6];
   out_2023089790930380716[24] = -state[5];
   out_2023089790930380716[25] = 0;
   out_2023089790930380716[26] = state[3];
   out_2023089790930380716[27] = 0;
   out_2023089790930380716[28] = 0;
   out_2023089790930380716[29] = 0;
   out_2023089790930380716[30] = 0;
   out_2023089790930380716[31] = 1;
   out_2023089790930380716[32] = 0;
   out_2023089790930380716[33] = 0;
   out_2023089790930380716[34] = 1;
   out_2023089790930380716[35] = 0;
   out_2023089790930380716[36] = 9.8100000000000005*sin(state[0])*cos(state[1]);
   out_2023089790930380716[37] = 9.8100000000000005*sin(state[1])*cos(state[0]);
   out_2023089790930380716[38] = 0;
   out_2023089790930380716[39] = -state[7];
   out_2023089790930380716[40] = state[6];
   out_2023089790930380716[41] = 0;
   out_2023089790930380716[42] = state[4];
   out_2023089790930380716[43] = -state[3];
   out_2023089790930380716[44] = 0;
   out_2023089790930380716[45] = 0;
   out_2023089790930380716[46] = 0;
   out_2023089790930380716[47] = 0;
   out_2023089790930380716[48] = 0;
   out_2023089790930380716[49] = 0;
   out_2023089790930380716[50] = 1;
   out_2023089790930380716[51] = 0;
   out_2023089790930380716[52] = 0;
   out_2023089790930380716[53] = 1;
}
void h_13(double *state, double *unused, double *out_9053249679863768891) {
   out_9053249679863768891[0] = state[3];
   out_9053249679863768891[1] = state[4];
   out_9053249679863768891[2] = state[5];
}
void H_13(double *state, double *unused, double *out_8644130862192773811) {
   out_8644130862192773811[0] = 0;
   out_8644130862192773811[1] = 0;
   out_8644130862192773811[2] = 0;
   out_8644130862192773811[3] = 1;
   out_8644130862192773811[4] = 0;
   out_8644130862192773811[5] = 0;
   out_8644130862192773811[6] = 0;
   out_8644130862192773811[7] = 0;
   out_8644130862192773811[8] = 0;
   out_8644130862192773811[9] = 0;
   out_8644130862192773811[10] = 0;
   out_8644130862192773811[11] = 0;
   out_8644130862192773811[12] = 0;
   out_8644130862192773811[13] = 0;
   out_8644130862192773811[14] = 0;
   out_8644130862192773811[15] = 0;
   out_8644130862192773811[16] = 0;
   out_8644130862192773811[17] = 0;
   out_8644130862192773811[18] = 0;
   out_8644130862192773811[19] = 0;
   out_8644130862192773811[20] = 0;
   out_8644130862192773811[21] = 0;
   out_8644130862192773811[22] = 1;
   out_8644130862192773811[23] = 0;
   out_8644130862192773811[24] = 0;
   out_8644130862192773811[25] = 0;
   out_8644130862192773811[26] = 0;
   out_8644130862192773811[27] = 0;
   out_8644130862192773811[28] = 0;
   out_8644130862192773811[29] = 0;
   out_8644130862192773811[30] = 0;
   out_8644130862192773811[31] = 0;
   out_8644130862192773811[32] = 0;
   out_8644130862192773811[33] = 0;
   out_8644130862192773811[34] = 0;
   out_8644130862192773811[35] = 0;
   out_8644130862192773811[36] = 0;
   out_8644130862192773811[37] = 0;
   out_8644130862192773811[38] = 0;
   out_8644130862192773811[39] = 0;
   out_8644130862192773811[40] = 0;
   out_8644130862192773811[41] = 1;
   out_8644130862192773811[42] = 0;
   out_8644130862192773811[43] = 0;
   out_8644130862192773811[44] = 0;
   out_8644130862192773811[45] = 0;
   out_8644130862192773811[46] = 0;
   out_8644130862192773811[47] = 0;
   out_8644130862192773811[48] = 0;
   out_8644130862192773811[49] = 0;
   out_8644130862192773811[50] = 0;
   out_8644130862192773811[51] = 0;
   out_8644130862192773811[52] = 0;
   out_8644130862192773811[53] = 0;
}
void h_14(double *state, double *unused, double *out_4477181417604917305) {
   out_4477181417604917305[0] = state[6];
   out_4477181417604917305[1] = state[7];
   out_4477181417604917305[2] = state[8];
}
void H_14(double *state, double *unused, double *out_9051646180509626077) {
   out_9051646180509626077[0] = 0;
   out_9051646180509626077[1] = 0;
   out_9051646180509626077[2] = 0;
   out_9051646180509626077[3] = 0;
   out_9051646180509626077[4] = 0;
   out_9051646180509626077[5] = 0;
   out_9051646180509626077[6] = 1;
   out_9051646180509626077[7] = 0;
   out_9051646180509626077[8] = 0;
   out_9051646180509626077[9] = 0;
   out_9051646180509626077[10] = 0;
   out_9051646180509626077[11] = 0;
   out_9051646180509626077[12] = 0;
   out_9051646180509626077[13] = 0;
   out_9051646180509626077[14] = 0;
   out_9051646180509626077[15] = 0;
   out_9051646180509626077[16] = 0;
   out_9051646180509626077[17] = 0;
   out_9051646180509626077[18] = 0;
   out_9051646180509626077[19] = 0;
   out_9051646180509626077[20] = 0;
   out_9051646180509626077[21] = 0;
   out_9051646180509626077[22] = 0;
   out_9051646180509626077[23] = 0;
   out_9051646180509626077[24] = 0;
   out_9051646180509626077[25] = 1;
   out_9051646180509626077[26] = 0;
   out_9051646180509626077[27] = 0;
   out_9051646180509626077[28] = 0;
   out_9051646180509626077[29] = 0;
   out_9051646180509626077[30] = 0;
   out_9051646180509626077[31] = 0;
   out_9051646180509626077[32] = 0;
   out_9051646180509626077[33] = 0;
   out_9051646180509626077[34] = 0;
   out_9051646180509626077[35] = 0;
   out_9051646180509626077[36] = 0;
   out_9051646180509626077[37] = 0;
   out_9051646180509626077[38] = 0;
   out_9051646180509626077[39] = 0;
   out_9051646180509626077[40] = 0;
   out_9051646180509626077[41] = 0;
   out_9051646180509626077[42] = 0;
   out_9051646180509626077[43] = 0;
   out_9051646180509626077[44] = 1;
   out_9051646180509626077[45] = 0;
   out_9051646180509626077[46] = 0;
   out_9051646180509626077[47] = 0;
   out_9051646180509626077[48] = 0;
   out_9051646180509626077[49] = 0;
   out_9051646180509626077[50] = 0;
   out_9051646180509626077[51] = 0;
   out_9051646180509626077[52] = 0;
   out_9051646180509626077[53] = 0;
}
#include <eigen3/Eigen/Dense>
#include <iostream>

typedef Eigen::Matrix<double, DIM, DIM, Eigen::RowMajor> DDM;
typedef Eigen::Matrix<double, EDIM, EDIM, Eigen::RowMajor> EEM;
typedef Eigen::Matrix<double, DIM, EDIM, Eigen::RowMajor> DEM;

void predict(double *in_x, double *in_P, double *in_Q, double dt) {
  typedef Eigen::Matrix<double, MEDIM, MEDIM, Eigen::RowMajor> RRM;

  double nx[DIM] = {0};
  double in_F[EDIM*EDIM] = {0};

  // functions from sympy
  f_fun(in_x, dt, nx);
  F_fun(in_x, dt, in_F);


  EEM F(in_F);
  EEM P(in_P);
  EEM Q(in_Q);

  RRM F_main = F.topLeftCorner(MEDIM, MEDIM);
  P.topLeftCorner(MEDIM, MEDIM) = (F_main * P.topLeftCorner(MEDIM, MEDIM)) * F_main.transpose();
  P.topRightCorner(MEDIM, EDIM - MEDIM) = F_main * P.topRightCorner(MEDIM, EDIM - MEDIM);
  P.bottomLeftCorner(EDIM - MEDIM, MEDIM) = P.bottomLeftCorner(EDIM - MEDIM, MEDIM) * F_main.transpose();

  P = P + dt*Q;

  // copy out state
  memcpy(in_x, nx, DIM * sizeof(double));
  memcpy(in_P, P.data(), EDIM * EDIM * sizeof(double));
}

// note: extra_args dim only correct when null space projecting
// otherwise 1
template <int ZDIM, int EADIM, bool MAHA_TEST>
void update(double *in_x, double *in_P, Hfun h_fun, Hfun H_fun, Hfun Hea_fun, double *in_z, double *in_R, double *in_ea, double MAHA_THRESHOLD) {
  typedef Eigen::Matrix<double, ZDIM, ZDIM, Eigen::RowMajor> ZZM;
  typedef Eigen::Matrix<double, ZDIM, DIM, Eigen::RowMajor> ZDM;
  typedef Eigen::Matrix<double, Eigen::Dynamic, EDIM, Eigen::RowMajor> XEM;
  //typedef Eigen::Matrix<double, EDIM, ZDIM, Eigen::RowMajor> EZM;
  typedef Eigen::Matrix<double, Eigen::Dynamic, 1> X1M;
  typedef Eigen::Matrix<double, Eigen::Dynamic, Eigen::Dynamic, Eigen::RowMajor> XXM;

  double in_hx[ZDIM] = {0};
  double in_H[ZDIM * DIM] = {0};
  double in_H_mod[EDIM * DIM] = {0};
  double delta_x[EDIM] = {0};
  double x_new[DIM] = {0};


  // state x, P
  Eigen::Matrix<double, ZDIM, 1> z(in_z);
  EEM P(in_P);
  ZZM pre_R(in_R);

  // functions from sympy
  h_fun(in_x, in_ea, in_hx);
  H_fun(in_x, in_ea, in_H);
  ZDM pre_H(in_H);

  // get y (y = z - hx)
  Eigen::Matrix<double, ZDIM, 1> pre_y(in_hx); pre_y = z - pre_y;
  X1M y; XXM H; XXM R;
  if (Hea_fun){
    typedef Eigen::Matrix<double, ZDIM, EADIM, Eigen::RowMajor> ZAM;
    double in_Hea[ZDIM * EADIM] = {0};
    Hea_fun(in_x, in_ea, in_Hea);
    ZAM Hea(in_Hea);
    XXM A = Hea.transpose().fullPivLu().kernel();


    y = A.transpose() * pre_y;
    H = A.transpose() * pre_H;
    R = A.transpose() * pre_R * A;
  } else {
    y = pre_y;
    H = pre_H;
    R = pre_R;
  }
  // get modified H
  H_mod_fun(in_x, in_H_mod);
  DEM H_mod(in_H_mod);
  XEM H_err = H * H_mod;

  // Do mahalobis distance test
  if (MAHA_TEST){
    XXM a = (H_err * P * H_err.transpose() + R).inverse();
    double maha_dist = y.transpose() * a * y;
    if (maha_dist > MAHA_THRESHOLD){
      R = 1.0e16 * R;
    }
  }

  // Outlier resilient weighting
  double weight = 1;//(1.5)/(1 + y.squaredNorm()/R.sum());

  // kalman gains and I_KH
  XXM S = ((H_err * P) * H_err.transpose()) + R/weight;
  XEM KT = S.fullPivLu().solve(H_err * P.transpose());
  //EZM K = KT.transpose(); TODO: WHY DOES THIS NOT COMPILE?
  //EZM K = S.fullPivLu().solve(H_err * P.transpose()).transpose();
  //std::cout << "Here is the matrix rot:\n" << K << std::endl;
  EEM I_KH = Eigen::Matrix<double, EDIM, EDIM>::Identity() - (KT.transpose() * H_err);

  // update state by injecting dx
  Eigen::Matrix<double, EDIM, 1> dx(delta_x);
  dx  = (KT.transpose() * y);
  memcpy(delta_x, dx.data(), EDIM * sizeof(double));
  err_fun(in_x, delta_x, x_new);
  Eigen::Matrix<double, DIM, 1> x(x_new);

  // update cov
  P = ((I_KH * P) * I_KH.transpose()) + ((KT.transpose() * R) * KT);

  // copy out state
  memcpy(in_x, x.data(), DIM * sizeof(double));
  memcpy(in_P, P.data(), EDIM * EDIM * sizeof(double));
  memcpy(in_z, y.data(), y.rows() * sizeof(double));
}




}
extern "C" {

void pose_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_4, H_4, NULL, in_z, in_R, in_ea, MAHA_THRESH_4);
}
void pose_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_10, H_10, NULL, in_z, in_R, in_ea, MAHA_THRESH_10);
}
void pose_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_13, H_13, NULL, in_z, in_R, in_ea, MAHA_THRESH_13);
}
void pose_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<3, 3, 0>(in_x, in_P, h_14, H_14, NULL, in_z, in_R, in_ea, MAHA_THRESH_14);
}
void pose_err_fun(double *nom_x, double *delta_x, double *out_2264451499323308342) {
  err_fun(nom_x, delta_x, out_2264451499323308342);
}
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_794307928531242526) {
  inv_err_fun(nom_x, true_x, out_794307928531242526);
}
void pose_H_mod_fun(double *state, double *out_8706079115651390263) {
  H_mod_fun(state, out_8706079115651390263);
}
void pose_f_fun(double *state, double dt, double *out_2271721156664641205) {
  f_fun(state,  dt, out_2271721156664641205);
}
void pose_F_fun(double *state, double dt, double *out_6353241162681593562) {
  F_fun(state,  dt, out_6353241162681593562);
}
void pose_h_4(double *state, double *unused, double *out_3670925481762958741) {
  h_4(state, unused, out_3670925481762958741);
}
void pose_H_4(double *state, double *unused, double *out_5968857748214253781) {
  H_4(state, unused, out_5968857748214253781);
}
void pose_h_10(double *state, double *unused, double *out_3138968732099247931) {
  h_10(state, unused, out_3138968732099247931);
}
void pose_H_10(double *state, double *unused, double *out_2023089790930380716) {
  H_10(state, unused, out_2023089790930380716);
}
void pose_h_13(double *state, double *unused, double *out_9053249679863768891) {
  h_13(state, unused, out_9053249679863768891);
}
void pose_H_13(double *state, double *unused, double *out_8644130862192773811) {
  H_13(state, unused, out_8644130862192773811);
}
void pose_h_14(double *state, double *unused, double *out_4477181417604917305) {
  h_14(state, unused, out_4477181417604917305);
}
void pose_H_14(double *state, double *unused, double *out_9051646180509626077) {
  H_14(state, unused, out_9051646180509626077);
}
void pose_predict(double *in_x, double *in_P, double *in_Q, double dt) {
  predict(in_x, in_P, in_Q, dt);
}
}

const EKF pose = {
  .name = "pose",
  .kinds = { 4, 10, 13, 14 },
  .feature_kinds = {  },
  .f_fun = pose_f_fun,
  .F_fun = pose_F_fun,
  .err_fun = pose_err_fun,
  .inv_err_fun = pose_inv_err_fun,
  .H_mod_fun = pose_H_mod_fun,
  .predict = pose_predict,
  .hs = {
    { 4, pose_h_4 },
    { 10, pose_h_10 },
    { 13, pose_h_13 },
    { 14, pose_h_14 },
  },
  .Hs = {
    { 4, pose_H_4 },
    { 10, pose_H_10 },
    { 13, pose_H_13 },
    { 14, pose_H_14 },
  },
  .updates = {
    { 4, pose_update_4 },
    { 10, pose_update_10 },
    { 13, pose_update_13 },
    { 14, pose_update_14 },
  },
  .Hes = {
  },
  .sets = {
  },
  .extra_routines = {
  },
};

ekf_lib_init(pose)
