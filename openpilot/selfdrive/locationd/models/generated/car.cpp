#include "car.h"

namespace {
#define DIM 9
#define EDIM 9
#define MEDIM 9
typedef void (*Hfun)(double *, double *, double *);

double rotational_inertia;

void set_rotational_inertia(double x){ rotational_inertia = x;}

double center_to_front;

void set_center_to_front(double x){ center_to_front = x;}

double center_to_rear;

void set_center_to_rear(double x){ center_to_rear = x;}

double stiffness_front;

void set_stiffness_front(double x){ stiffness_front = x;}

double stiffness_rear;

void set_stiffness_rear(double x){ stiffness_rear = x;}
const static double MAHA_THRESH_25 = 3.8414588206941227;
const static double MAHA_THRESH_24 = 5.991464547107981;
const static double MAHA_THRESH_30 = 3.8414588206941227;
const static double MAHA_THRESH_26 = 3.8414588206941227;
const static double MAHA_THRESH_27 = 3.8414588206941227;
const static double MAHA_THRESH_29 = 3.8414588206941227;
const static double MAHA_THRESH_28 = 3.8414588206941227;
const static double MAHA_THRESH_31 = 3.8414588206941227;

/******************************************************************************
 *                      Code generated with SymPy 1.14.0                      *
 *                                                                            *
 *              See http://www.sympy.org/ for more information.               *
 *                                                                            *
 *                         This file is part of 'ekf'                         *
 ******************************************************************************/
void err_fun(double *nom_x, double *delta_x, double *out_1575268965855262181) {
   out_1575268965855262181[0] = delta_x[0] + nom_x[0];
   out_1575268965855262181[1] = delta_x[1] + nom_x[1];
   out_1575268965855262181[2] = delta_x[2] + nom_x[2];
   out_1575268965855262181[3] = delta_x[3] + nom_x[3];
   out_1575268965855262181[4] = delta_x[4] + nom_x[4];
   out_1575268965855262181[5] = delta_x[5] + nom_x[5];
   out_1575268965855262181[6] = delta_x[6] + nom_x[6];
   out_1575268965855262181[7] = delta_x[7] + nom_x[7];
   out_1575268965855262181[8] = delta_x[8] + nom_x[8];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_3238151419928380429) {
   out_3238151419928380429[0] = -nom_x[0] + true_x[0];
   out_3238151419928380429[1] = -nom_x[1] + true_x[1];
   out_3238151419928380429[2] = -nom_x[2] + true_x[2];
   out_3238151419928380429[3] = -nom_x[3] + true_x[3];
   out_3238151419928380429[4] = -nom_x[4] + true_x[4];
   out_3238151419928380429[5] = -nom_x[5] + true_x[5];
   out_3238151419928380429[6] = -nom_x[6] + true_x[6];
   out_3238151419928380429[7] = -nom_x[7] + true_x[7];
   out_3238151419928380429[8] = -nom_x[8] + true_x[8];
}
void H_mod_fun(double *state, double *out_4848976732185714028) {
   out_4848976732185714028[0] = 1.0;
   out_4848976732185714028[1] = 0.0;
   out_4848976732185714028[2] = 0.0;
   out_4848976732185714028[3] = 0.0;
   out_4848976732185714028[4] = 0.0;
   out_4848976732185714028[5] = 0.0;
   out_4848976732185714028[6] = 0.0;
   out_4848976732185714028[7] = 0.0;
   out_4848976732185714028[8] = 0.0;
   out_4848976732185714028[9] = 0.0;
   out_4848976732185714028[10] = 1.0;
   out_4848976732185714028[11] = 0.0;
   out_4848976732185714028[12] = 0.0;
   out_4848976732185714028[13] = 0.0;
   out_4848976732185714028[14] = 0.0;
   out_4848976732185714028[15] = 0.0;
   out_4848976732185714028[16] = 0.0;
   out_4848976732185714028[17] = 0.0;
   out_4848976732185714028[18] = 0.0;
   out_4848976732185714028[19] = 0.0;
   out_4848976732185714028[20] = 1.0;
   out_4848976732185714028[21] = 0.0;
   out_4848976732185714028[22] = 0.0;
   out_4848976732185714028[23] = 0.0;
   out_4848976732185714028[24] = 0.0;
   out_4848976732185714028[25] = 0.0;
   out_4848976732185714028[26] = 0.0;
   out_4848976732185714028[27] = 0.0;
   out_4848976732185714028[28] = 0.0;
   out_4848976732185714028[29] = 0.0;
   out_4848976732185714028[30] = 1.0;
   out_4848976732185714028[31] = 0.0;
   out_4848976732185714028[32] = 0.0;
   out_4848976732185714028[33] = 0.0;
   out_4848976732185714028[34] = 0.0;
   out_4848976732185714028[35] = 0.0;
   out_4848976732185714028[36] = 0.0;
   out_4848976732185714028[37] = 0.0;
   out_4848976732185714028[38] = 0.0;
   out_4848976732185714028[39] = 0.0;
   out_4848976732185714028[40] = 1.0;
   out_4848976732185714028[41] = 0.0;
   out_4848976732185714028[42] = 0.0;
   out_4848976732185714028[43] = 0.0;
   out_4848976732185714028[44] = 0.0;
   out_4848976732185714028[45] = 0.0;
   out_4848976732185714028[46] = 0.0;
   out_4848976732185714028[47] = 0.0;
   out_4848976732185714028[48] = 0.0;
   out_4848976732185714028[49] = 0.0;
   out_4848976732185714028[50] = 1.0;
   out_4848976732185714028[51] = 0.0;
   out_4848976732185714028[52] = 0.0;
   out_4848976732185714028[53] = 0.0;
   out_4848976732185714028[54] = 0.0;
   out_4848976732185714028[55] = 0.0;
   out_4848976732185714028[56] = 0.0;
   out_4848976732185714028[57] = 0.0;
   out_4848976732185714028[58] = 0.0;
   out_4848976732185714028[59] = 0.0;
   out_4848976732185714028[60] = 1.0;
   out_4848976732185714028[61] = 0.0;
   out_4848976732185714028[62] = 0.0;
   out_4848976732185714028[63] = 0.0;
   out_4848976732185714028[64] = 0.0;
   out_4848976732185714028[65] = 0.0;
   out_4848976732185714028[66] = 0.0;
   out_4848976732185714028[67] = 0.0;
   out_4848976732185714028[68] = 0.0;
   out_4848976732185714028[69] = 0.0;
   out_4848976732185714028[70] = 1.0;
   out_4848976732185714028[71] = 0.0;
   out_4848976732185714028[72] = 0.0;
   out_4848976732185714028[73] = 0.0;
   out_4848976732185714028[74] = 0.0;
   out_4848976732185714028[75] = 0.0;
   out_4848976732185714028[76] = 0.0;
   out_4848976732185714028[77] = 0.0;
   out_4848976732185714028[78] = 0.0;
   out_4848976732185714028[79] = 0.0;
   out_4848976732185714028[80] = 1.0;
}
void f_fun(double *state, double dt, double *out_6846164785649407539) {
   out_6846164785649407539[0] = state[0];
   out_6846164785649407539[1] = state[1];
   out_6846164785649407539[2] = state[2];
   out_6846164785649407539[3] = state[3];
   out_6846164785649407539[4] = state[4];
   out_6846164785649407539[5] = dt*(stiffness_front*(-state[2] - state[3] + state[7])*state[0]/state[1] + (-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/state[4] + ((-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/state[4] - state[4])*state[6] - 9.8100000000000005*state[8]) + state[5];
   out_6846164785649407539[6] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*state[4])) + state[6];
   out_6846164785649407539[7] = state[7];
   out_6846164785649407539[8] = state[8];
}
void F_fun(double *state, double dt, double *out_7772111829331982749) {
   out_7772111829331982749[0] = 1;
   out_7772111829331982749[1] = 0;
   out_7772111829331982749[2] = 0;
   out_7772111829331982749[3] = 0;
   out_7772111829331982749[4] = 0;
   out_7772111829331982749[5] = 0;
   out_7772111829331982749[6] = 0;
   out_7772111829331982749[7] = 0;
   out_7772111829331982749[8] = 0;
   out_7772111829331982749[9] = 0;
   out_7772111829331982749[10] = 1;
   out_7772111829331982749[11] = 0;
   out_7772111829331982749[12] = 0;
   out_7772111829331982749[13] = 0;
   out_7772111829331982749[14] = 0;
   out_7772111829331982749[15] = 0;
   out_7772111829331982749[16] = 0;
   out_7772111829331982749[17] = 0;
   out_7772111829331982749[18] = 0;
   out_7772111829331982749[19] = 0;
   out_7772111829331982749[20] = 1;
   out_7772111829331982749[21] = 0;
   out_7772111829331982749[22] = 0;
   out_7772111829331982749[23] = 0;
   out_7772111829331982749[24] = 0;
   out_7772111829331982749[25] = 0;
   out_7772111829331982749[26] = 0;
   out_7772111829331982749[27] = 0;
   out_7772111829331982749[28] = 0;
   out_7772111829331982749[29] = 0;
   out_7772111829331982749[30] = 1;
   out_7772111829331982749[31] = 0;
   out_7772111829331982749[32] = 0;
   out_7772111829331982749[33] = 0;
   out_7772111829331982749[34] = 0;
   out_7772111829331982749[35] = 0;
   out_7772111829331982749[36] = 0;
   out_7772111829331982749[37] = 0;
   out_7772111829331982749[38] = 0;
   out_7772111829331982749[39] = 0;
   out_7772111829331982749[40] = 1;
   out_7772111829331982749[41] = 0;
   out_7772111829331982749[42] = 0;
   out_7772111829331982749[43] = 0;
   out_7772111829331982749[44] = 0;
   out_7772111829331982749[45] = dt*(stiffness_front*(-state[2] - state[3] + state[7])/state[1] + (-stiffness_front - stiffness_rear)*state[5]/state[4] + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[6]/state[4]);
   out_7772111829331982749[46] = -dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/pow(state[1], 2);
   out_7772111829331982749[47] = -dt*stiffness_front*state[0]/state[1];
   out_7772111829331982749[48] = -dt*stiffness_front*state[0]/state[1];
   out_7772111829331982749[49] = dt*(-(-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/pow(state[4], 2) + (-(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/pow(state[4], 2) - 1)*state[6]);
   out_7772111829331982749[50] = dt*(-stiffness_front*state[0] - stiffness_rear*state[0])/state[4] + 1;
   out_7772111829331982749[51] = dt*((-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/state[4] - state[4]);
   out_7772111829331982749[52] = dt*stiffness_front*state[0]/state[1];
   out_7772111829331982749[53] = -9.8100000000000005*dt;
   out_7772111829331982749[54] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front - pow(center_to_rear, 2)*stiffness_rear)*state[6]/(rotational_inertia*state[4]));
   out_7772111829331982749[55] = -center_to_front*dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*pow(state[1], 2));
   out_7772111829331982749[56] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_7772111829331982749[57] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_7772111829331982749[58] = dt*(-(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*pow(state[4], 2)) - (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*pow(state[4], 2)));
   out_7772111829331982749[59] = dt*(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(rotational_inertia*state[4]);
   out_7772111829331982749[60] = dt*(-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])/(rotational_inertia*state[4]) + 1;
   out_7772111829331982749[61] = center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_7772111829331982749[62] = 0;
   out_7772111829331982749[63] = 0;
   out_7772111829331982749[64] = 0;
   out_7772111829331982749[65] = 0;
   out_7772111829331982749[66] = 0;
   out_7772111829331982749[67] = 0;
   out_7772111829331982749[68] = 0;
   out_7772111829331982749[69] = 0;
   out_7772111829331982749[70] = 1;
   out_7772111829331982749[71] = 0;
   out_7772111829331982749[72] = 0;
   out_7772111829331982749[73] = 0;
   out_7772111829331982749[74] = 0;
   out_7772111829331982749[75] = 0;
   out_7772111829331982749[76] = 0;
   out_7772111829331982749[77] = 0;
   out_7772111829331982749[78] = 0;
   out_7772111829331982749[79] = 0;
   out_7772111829331982749[80] = 1;
}
void h_25(double *state, double *unused, double *out_553448128809687269) {
   out_553448128809687269[0] = state[6];
}
void H_25(double *state, double *unused, double *out_5615424494267921277) {
   out_5615424494267921277[0] = 0;
   out_5615424494267921277[1] = 0;
   out_5615424494267921277[2] = 0;
   out_5615424494267921277[3] = 0;
   out_5615424494267921277[4] = 0;
   out_5615424494267921277[5] = 0;
   out_5615424494267921277[6] = 1;
   out_5615424494267921277[7] = 0;
   out_5615424494267921277[8] = 0;
}
void h_24(double *state, double *unused, double *out_3366397800712945100) {
   out_3366397800712945100[0] = state[4];
   out_3366397800712945100[1] = state[5];
}
void H_24(double *state, double *unused, double *out_2231929516606100785) {
   out_2231929516606100785[0] = 0;
   out_2231929516606100785[1] = 0;
   out_2231929516606100785[2] = 0;
   out_2231929516606100785[3] = 0;
   out_2231929516606100785[4] = 1;
   out_2231929516606100785[5] = 0;
   out_2231929516606100785[6] = 0;
   out_2231929516606100785[7] = 0;
   out_2231929516606100785[8] = 0;
   out_2231929516606100785[9] = 0;
   out_2231929516606100785[10] = 0;
   out_2231929516606100785[11] = 0;
   out_2231929516606100785[12] = 0;
   out_2231929516606100785[13] = 0;
   out_2231929516606100785[14] = 1;
   out_2231929516606100785[15] = 0;
   out_2231929516606100785[16] = 0;
   out_2231929516606100785[17] = 0;
}
void h_30(double *state, double *unused, double *out_8086429347908854615) {
   out_8086429347908854615[0] = state[4];
}
void H_30(double *state, double *unused, double *out_8303623249314022141) {
   out_8303623249314022141[0] = 0;
   out_8303623249314022141[1] = 0;
   out_8303623249314022141[2] = 0;
   out_8303623249314022141[3] = 0;
   out_8303623249314022141[4] = 1;
   out_8303623249314022141[5] = 0;
   out_8303623249314022141[6] = 0;
   out_8303623249314022141[7] = 0;
   out_8303623249314022141[8] = 0;
}
void h_26(double *state, double *unused, double *out_8689745232585332132) {
   out_8689745232585332132[0] = state[7];
}
void H_26(double *state, double *unused, double *out_9089816260567574115) {
   out_9089816260567574115[0] = 0;
   out_9089816260567574115[1] = 0;
   out_9089816260567574115[2] = 0;
   out_9089816260567574115[3] = 0;
   out_9089816260567574115[4] = 0;
   out_9089816260567574115[5] = 0;
   out_9089816260567574115[6] = 0;
   out_9089816260567574115[7] = 1;
   out_9089816260567574115[8] = 0;
}
void h_27(double *state, double *unused, double *out_9141610810614528677) {
   out_9141610810614528677[0] = state[3];
}
void H_27(double *state, double *unused, double *out_6128859937513597230) {
   out_6128859937513597230[0] = 0;
   out_6128859937513597230[1] = 0;
   out_6128859937513597230[2] = 0;
   out_6128859937513597230[3] = 1;
   out_6128859937513597230[4] = 0;
   out_6128859937513597230[5] = 0;
   out_6128859937513597230[6] = 0;
   out_6128859937513597230[7] = 0;
   out_6128859937513597230[8] = 0;
}
void h_29(double *state, double *unused, double *out_9029939200810517050) {
   out_9029939200810517050[0] = state[1];
}
void H_29(double *state, double *unused, double *out_8813854593628414325) {
   out_8813854593628414325[0] = 0;
   out_8813854593628414325[1] = 1;
   out_8813854593628414325[2] = 0;
   out_8813854593628414325[3] = 0;
   out_8813854593628414325[4] = 0;
   out_8813854593628414325[5] = 0;
   out_8813854593628414325[6] = 0;
   out_8813854593628414325[7] = 0;
   out_8813854593628414325[8] = 0;
}
void h_28(double *state, double *unused, double *out_6537205489805831026) {
   out_6537205489805831026[0] = state[0];
}
void H_28(double *state, double *unused, double *out_3731455576558883751) {
   out_3731455576558883751[0] = 1;
   out_3731455576558883751[1] = 0;
   out_3731455576558883751[2] = 0;
   out_3731455576558883751[3] = 0;
   out_3731455576558883751[4] = 0;
   out_3731455576558883751[5] = 0;
   out_3731455576558883751[6] = 0;
   out_3731455576558883751[7] = 0;
   out_3731455576558883751[8] = 0;
}
void h_31(double *state, double *unused, double *out_278254066525181380) {
   out_278254066525181380[0] = state[8];
}
void H_31(double *state, double *unused, double *out_8463608158334222639) {
   out_8463608158334222639[0] = 0;
   out_8463608158334222639[1] = 0;
   out_8463608158334222639[2] = 0;
   out_8463608158334222639[3] = 0;
   out_8463608158334222639[4] = 0;
   out_8463608158334222639[5] = 0;
   out_8463608158334222639[6] = 0;
   out_8463608158334222639[7] = 0;
   out_8463608158334222639[8] = 1;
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

void car_update_25(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_25, H_25, NULL, in_z, in_R, in_ea, MAHA_THRESH_25);
}
void car_update_24(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<2, 3, 0>(in_x, in_P, h_24, H_24, NULL, in_z, in_R, in_ea, MAHA_THRESH_24);
}
void car_update_30(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_30, H_30, NULL, in_z, in_R, in_ea, MAHA_THRESH_30);
}
void car_update_26(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_26, H_26, NULL, in_z, in_R, in_ea, MAHA_THRESH_26);
}
void car_update_27(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_27, H_27, NULL, in_z, in_R, in_ea, MAHA_THRESH_27);
}
void car_update_29(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_29, H_29, NULL, in_z, in_R, in_ea, MAHA_THRESH_29);
}
void car_update_28(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_28, H_28, NULL, in_z, in_R, in_ea, MAHA_THRESH_28);
}
void car_update_31(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea) {
  update<1, 3, 0>(in_x, in_P, h_31, H_31, NULL, in_z, in_R, in_ea, MAHA_THRESH_31);
}
void car_err_fun(double *nom_x, double *delta_x, double *out_1575268965855262181) {
  err_fun(nom_x, delta_x, out_1575268965855262181);
}
void car_inv_err_fun(double *nom_x, double *true_x, double *out_3238151419928380429) {
  inv_err_fun(nom_x, true_x, out_3238151419928380429);
}
void car_H_mod_fun(double *state, double *out_4848976732185714028) {
  H_mod_fun(state, out_4848976732185714028);
}
void car_f_fun(double *state, double dt, double *out_6846164785649407539) {
  f_fun(state,  dt, out_6846164785649407539);
}
void car_F_fun(double *state, double dt, double *out_7772111829331982749) {
  F_fun(state,  dt, out_7772111829331982749);
}
void car_h_25(double *state, double *unused, double *out_553448128809687269) {
  h_25(state, unused, out_553448128809687269);
}
void car_H_25(double *state, double *unused, double *out_5615424494267921277) {
  H_25(state, unused, out_5615424494267921277);
}
void car_h_24(double *state, double *unused, double *out_3366397800712945100) {
  h_24(state, unused, out_3366397800712945100);
}
void car_H_24(double *state, double *unused, double *out_2231929516606100785) {
  H_24(state, unused, out_2231929516606100785);
}
void car_h_30(double *state, double *unused, double *out_8086429347908854615) {
  h_30(state, unused, out_8086429347908854615);
}
void car_H_30(double *state, double *unused, double *out_8303623249314022141) {
  H_30(state, unused, out_8303623249314022141);
}
void car_h_26(double *state, double *unused, double *out_8689745232585332132) {
  h_26(state, unused, out_8689745232585332132);
}
void car_H_26(double *state, double *unused, double *out_9089816260567574115) {
  H_26(state, unused, out_9089816260567574115);
}
void car_h_27(double *state, double *unused, double *out_9141610810614528677) {
  h_27(state, unused, out_9141610810614528677);
}
void car_H_27(double *state, double *unused, double *out_6128859937513597230) {
  H_27(state, unused, out_6128859937513597230);
}
void car_h_29(double *state, double *unused, double *out_9029939200810517050) {
  h_29(state, unused, out_9029939200810517050);
}
void car_H_29(double *state, double *unused, double *out_8813854593628414325) {
  H_29(state, unused, out_8813854593628414325);
}
void car_h_28(double *state, double *unused, double *out_6537205489805831026) {
  h_28(state, unused, out_6537205489805831026);
}
void car_H_28(double *state, double *unused, double *out_3731455576558883751) {
  H_28(state, unused, out_3731455576558883751);
}
void car_h_31(double *state, double *unused, double *out_278254066525181380) {
  h_31(state, unused, out_278254066525181380);
}
void car_H_31(double *state, double *unused, double *out_8463608158334222639) {
  H_31(state, unused, out_8463608158334222639);
}
void car_predict(double *in_x, double *in_P, double *in_Q, double dt) {
  predict(in_x, in_P, in_Q, dt);
}
void car_set_rotational_inertia(double x) {
  set_rotational_inertia(x);
}
void car_set_center_to_front(double x) {
  set_center_to_front(x);
}
void car_set_center_to_rear(double x) {
  set_center_to_rear(x);
}
void car_set_stiffness_front(double x) {
  set_stiffness_front(x);
}
void car_set_stiffness_rear(double x) {
  set_stiffness_rear(x);
}
}

const EKF car = {
  .name = "car",
  .kinds = { 25, 24, 30, 26, 27, 29, 28, 31 },
  .feature_kinds = {  },
  .f_fun = car_f_fun,
  .F_fun = car_F_fun,
  .err_fun = car_err_fun,
  .inv_err_fun = car_inv_err_fun,
  .H_mod_fun = car_H_mod_fun,
  .predict = car_predict,
  .hs = {
    { 25, car_h_25 },
    { 24, car_h_24 },
    { 30, car_h_30 },
    { 26, car_h_26 },
    { 27, car_h_27 },
    { 29, car_h_29 },
    { 28, car_h_28 },
    { 31, car_h_31 },
  },
  .Hs = {
    { 25, car_H_25 },
    { 24, car_H_24 },
    { 30, car_H_30 },
    { 26, car_H_26 },
    { 27, car_H_27 },
    { 29, car_H_29 },
    { 28, car_H_28 },
    { 31, car_H_31 },
  },
  .updates = {
    { 25, car_update_25 },
    { 24, car_update_24 },
    { 30, car_update_30 },
    { 26, car_update_26 },
    { 27, car_update_27 },
    { 29, car_update_29 },
    { 28, car_update_28 },
    { 31, car_update_31 },
  },
  .Hes = {
  },
  .sets = {
    { "rotational_inertia", car_set_rotational_inertia },
    { "center_to_front", car_set_center_to_front },
    { "center_to_rear", car_set_center_to_rear },
    { "stiffness_front", car_set_stiffness_front },
    { "stiffness_rear", car_set_stiffness_rear },
  },
  .extra_routines = {
  },
};

ekf_lib_init(car)
