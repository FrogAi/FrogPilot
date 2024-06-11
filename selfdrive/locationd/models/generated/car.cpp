#include "car.h"

namespace {
#define DIM 9
#define EDIM 9
#define MEDIM 9
typedef void (*Hfun)(double *, double *, double *);

double mass;

void set_mass(double x){ mass = x;}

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
 *                       Code generated with SymPy 1.12                       *
 *                                                                            *
 *              See http://www.sympy.org/ for more information.               *
 *                                                                            *
 *                         This file is part of 'ekf'                         *
 ******************************************************************************/
void err_fun(double *nom_x, double *delta_x, double *out_9203455608295346228) {
   out_9203455608295346228[0] = delta_x[0] + nom_x[0];
   out_9203455608295346228[1] = delta_x[1] + nom_x[1];
   out_9203455608295346228[2] = delta_x[2] + nom_x[2];
   out_9203455608295346228[3] = delta_x[3] + nom_x[3];
   out_9203455608295346228[4] = delta_x[4] + nom_x[4];
   out_9203455608295346228[5] = delta_x[5] + nom_x[5];
   out_9203455608295346228[6] = delta_x[6] + nom_x[6];
   out_9203455608295346228[7] = delta_x[7] + nom_x[7];
   out_9203455608295346228[8] = delta_x[8] + nom_x[8];
}
void inv_err_fun(double *nom_x, double *true_x, double *out_7541001044486577838) {
   out_7541001044486577838[0] = -nom_x[0] + true_x[0];
   out_7541001044486577838[1] = -nom_x[1] + true_x[1];
   out_7541001044486577838[2] = -nom_x[2] + true_x[2];
   out_7541001044486577838[3] = -nom_x[3] + true_x[3];
   out_7541001044486577838[4] = -nom_x[4] + true_x[4];
   out_7541001044486577838[5] = -nom_x[5] + true_x[5];
   out_7541001044486577838[6] = -nom_x[6] + true_x[6];
   out_7541001044486577838[7] = -nom_x[7] + true_x[7];
   out_7541001044486577838[8] = -nom_x[8] + true_x[8];
}
void H_mod_fun(double *state, double *out_6939287099313423917) {
   out_6939287099313423917[0] = 1.0;
   out_6939287099313423917[1] = 0;
   out_6939287099313423917[2] = 0;
   out_6939287099313423917[3] = 0;
   out_6939287099313423917[4] = 0;
   out_6939287099313423917[5] = 0;
   out_6939287099313423917[6] = 0;
   out_6939287099313423917[7] = 0;
   out_6939287099313423917[8] = 0;
   out_6939287099313423917[9] = 0;
   out_6939287099313423917[10] = 1.0;
   out_6939287099313423917[11] = 0;
   out_6939287099313423917[12] = 0;
   out_6939287099313423917[13] = 0;
   out_6939287099313423917[14] = 0;
   out_6939287099313423917[15] = 0;
   out_6939287099313423917[16] = 0;
   out_6939287099313423917[17] = 0;
   out_6939287099313423917[18] = 0;
   out_6939287099313423917[19] = 0;
   out_6939287099313423917[20] = 1.0;
   out_6939287099313423917[21] = 0;
   out_6939287099313423917[22] = 0;
   out_6939287099313423917[23] = 0;
   out_6939287099313423917[24] = 0;
   out_6939287099313423917[25] = 0;
   out_6939287099313423917[26] = 0;
   out_6939287099313423917[27] = 0;
   out_6939287099313423917[28] = 0;
   out_6939287099313423917[29] = 0;
   out_6939287099313423917[30] = 1.0;
   out_6939287099313423917[31] = 0;
   out_6939287099313423917[32] = 0;
   out_6939287099313423917[33] = 0;
   out_6939287099313423917[34] = 0;
   out_6939287099313423917[35] = 0;
   out_6939287099313423917[36] = 0;
   out_6939287099313423917[37] = 0;
   out_6939287099313423917[38] = 0;
   out_6939287099313423917[39] = 0;
   out_6939287099313423917[40] = 1.0;
   out_6939287099313423917[41] = 0;
   out_6939287099313423917[42] = 0;
   out_6939287099313423917[43] = 0;
   out_6939287099313423917[44] = 0;
   out_6939287099313423917[45] = 0;
   out_6939287099313423917[46] = 0;
   out_6939287099313423917[47] = 0;
   out_6939287099313423917[48] = 0;
   out_6939287099313423917[49] = 0;
   out_6939287099313423917[50] = 1.0;
   out_6939287099313423917[51] = 0;
   out_6939287099313423917[52] = 0;
   out_6939287099313423917[53] = 0;
   out_6939287099313423917[54] = 0;
   out_6939287099313423917[55] = 0;
   out_6939287099313423917[56] = 0;
   out_6939287099313423917[57] = 0;
   out_6939287099313423917[58] = 0;
   out_6939287099313423917[59] = 0;
   out_6939287099313423917[60] = 1.0;
   out_6939287099313423917[61] = 0;
   out_6939287099313423917[62] = 0;
   out_6939287099313423917[63] = 0;
   out_6939287099313423917[64] = 0;
   out_6939287099313423917[65] = 0;
   out_6939287099313423917[66] = 0;
   out_6939287099313423917[67] = 0;
   out_6939287099313423917[68] = 0;
   out_6939287099313423917[69] = 0;
   out_6939287099313423917[70] = 1.0;
   out_6939287099313423917[71] = 0;
   out_6939287099313423917[72] = 0;
   out_6939287099313423917[73] = 0;
   out_6939287099313423917[74] = 0;
   out_6939287099313423917[75] = 0;
   out_6939287099313423917[76] = 0;
   out_6939287099313423917[77] = 0;
   out_6939287099313423917[78] = 0;
   out_6939287099313423917[79] = 0;
   out_6939287099313423917[80] = 1.0;
}
void f_fun(double *state, double dt, double *out_4836570190732584335) {
   out_4836570190732584335[0] = state[0];
   out_4836570190732584335[1] = state[1];
   out_4836570190732584335[2] = state[2];
   out_4836570190732584335[3] = state[3];
   out_4836570190732584335[4] = state[4];
   out_4836570190732584335[5] = dt*((-state[4] + (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(mass*state[4]))*state[6] - 9.8000000000000007*state[8] + stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(mass*state[1]) + (-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/(mass*state[4])) + state[5];
   out_4836570190732584335[6] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*state[4])) + state[6];
   out_4836570190732584335[7] = state[7];
   out_4836570190732584335[8] = state[8];
}
void F_fun(double *state, double dt, double *out_7776537442951440687) {
   out_7776537442951440687[0] = 1;
   out_7776537442951440687[1] = 0;
   out_7776537442951440687[2] = 0;
   out_7776537442951440687[3] = 0;
   out_7776537442951440687[4] = 0;
   out_7776537442951440687[5] = 0;
   out_7776537442951440687[6] = 0;
   out_7776537442951440687[7] = 0;
   out_7776537442951440687[8] = 0;
   out_7776537442951440687[9] = 0;
   out_7776537442951440687[10] = 1;
   out_7776537442951440687[11] = 0;
   out_7776537442951440687[12] = 0;
   out_7776537442951440687[13] = 0;
   out_7776537442951440687[14] = 0;
   out_7776537442951440687[15] = 0;
   out_7776537442951440687[16] = 0;
   out_7776537442951440687[17] = 0;
   out_7776537442951440687[18] = 0;
   out_7776537442951440687[19] = 0;
   out_7776537442951440687[20] = 1;
   out_7776537442951440687[21] = 0;
   out_7776537442951440687[22] = 0;
   out_7776537442951440687[23] = 0;
   out_7776537442951440687[24] = 0;
   out_7776537442951440687[25] = 0;
   out_7776537442951440687[26] = 0;
   out_7776537442951440687[27] = 0;
   out_7776537442951440687[28] = 0;
   out_7776537442951440687[29] = 0;
   out_7776537442951440687[30] = 1;
   out_7776537442951440687[31] = 0;
   out_7776537442951440687[32] = 0;
   out_7776537442951440687[33] = 0;
   out_7776537442951440687[34] = 0;
   out_7776537442951440687[35] = 0;
   out_7776537442951440687[36] = 0;
   out_7776537442951440687[37] = 0;
   out_7776537442951440687[38] = 0;
   out_7776537442951440687[39] = 0;
   out_7776537442951440687[40] = 1;
   out_7776537442951440687[41] = 0;
   out_7776537442951440687[42] = 0;
   out_7776537442951440687[43] = 0;
   out_7776537442951440687[44] = 0;
   out_7776537442951440687[45] = dt*(stiffness_front*(-state[2] - state[3] + state[7])/(mass*state[1]) + (-stiffness_front - stiffness_rear)*state[5]/(mass*state[4]) + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[6]/(mass*state[4]));
   out_7776537442951440687[46] = -dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(mass*pow(state[1], 2));
   out_7776537442951440687[47] = -dt*stiffness_front*state[0]/(mass*state[1]);
   out_7776537442951440687[48] = -dt*stiffness_front*state[0]/(mass*state[1]);
   out_7776537442951440687[49] = dt*((-1 - (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(mass*pow(state[4], 2)))*state[6] - (-stiffness_front*state[0] - stiffness_rear*state[0])*state[5]/(mass*pow(state[4], 2)));
   out_7776537442951440687[50] = dt*(-stiffness_front*state[0] - stiffness_rear*state[0])/(mass*state[4]) + 1;
   out_7776537442951440687[51] = dt*(-state[4] + (-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(mass*state[4]));
   out_7776537442951440687[52] = dt*stiffness_front*state[0]/(mass*state[1]);
   out_7776537442951440687[53] = -9.8000000000000007*dt;
   out_7776537442951440687[54] = dt*(center_to_front*stiffness_front*(-state[2] - state[3] + state[7])/(rotational_inertia*state[1]) + (-center_to_front*stiffness_front + center_to_rear*stiffness_rear)*state[5]/(rotational_inertia*state[4]) + (-pow(center_to_front, 2)*stiffness_front - pow(center_to_rear, 2)*stiffness_rear)*state[6]/(rotational_inertia*state[4]));
   out_7776537442951440687[55] = -center_to_front*dt*stiffness_front*(-state[2] - state[3] + state[7])*state[0]/(rotational_inertia*pow(state[1], 2));
   out_7776537442951440687[56] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_7776537442951440687[57] = -center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_7776537442951440687[58] = dt*(-(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])*state[5]/(rotational_inertia*pow(state[4], 2)) - (-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])*state[6]/(rotational_inertia*pow(state[4], 2)));
   out_7776537442951440687[59] = dt*(-center_to_front*stiffness_front*state[0] + center_to_rear*stiffness_rear*state[0])/(rotational_inertia*state[4]);
   out_7776537442951440687[60] = dt*(-pow(center_to_front, 2)*stiffness_front*state[0] - pow(center_to_rear, 2)*stiffness_rear*state[0])/(rotational_inertia*state[4]) + 1;
   out_7776537442951440687[61] = center_to_front*dt*stiffness_front*state[0]/(rotational_inertia*state[1]);
   out_7776537442951440687[62] = 0;
   out_7776537442951440687[63] = 0;
   out_7776537442951440687[64] = 0;
   out_7776537442951440687[65] = 0;
   out_7776537442951440687[66] = 0;
   out_7776537442951440687[67] = 0;
   out_7776537442951440687[68] = 0;
   out_7776537442951440687[69] = 0;
   out_7776537442951440687[70] = 1;
   out_7776537442951440687[71] = 0;
   out_7776537442951440687[72] = 0;
   out_7776537442951440687[73] = 0;
   out_7776537442951440687[74] = 0;
   out_7776537442951440687[75] = 0;
   out_7776537442951440687[76] = 0;
   out_7776537442951440687[77] = 0;
   out_7776537442951440687[78] = 0;
   out_7776537442951440687[79] = 0;
   out_7776537442951440687[80] = 1;
}
void h_25(double *state, double *unused, double *out_3680625860721364218) {
   out_3680625860721364218[0] = state[6];
}
void H_25(double *state, double *unused, double *out_3032274033660807582) {
   out_3032274033660807582[0] = 0;
   out_3032274033660807582[1] = 0;
   out_3032274033660807582[2] = 0;
   out_3032274033660807582[3] = 0;
   out_3032274033660807582[4] = 0;
   out_3032274033660807582[5] = 0;
   out_3032274033660807582[6] = 1;
   out_3032274033660807582[7] = 0;
   out_3032274033660807582[8] = 0;
}
void h_24(double *state, double *unused, double *out_1969106402713646355) {
   out_1969106402713646355[0] = state[4];
   out_1969106402713646355[1] = state[5];
}
void H_24(double *state, double *unused, double *out_5204923632666307148) {
   out_5204923632666307148[0] = 0;
   out_5204923632666307148[1] = 0;
   out_5204923632666307148[2] = 0;
   out_5204923632666307148[3] = 0;
   out_5204923632666307148[4] = 1;
   out_5204923632666307148[5] = 0;
   out_5204923632666307148[6] = 0;
   out_5204923632666307148[7] = 0;
   out_5204923632666307148[8] = 0;
   out_5204923632666307148[9] = 0;
   out_5204923632666307148[10] = 0;
   out_5204923632666307148[11] = 0;
   out_5204923632666307148[12] = 0;
   out_5204923632666307148[13] = 0;
   out_5204923632666307148[14] = 1;
   out_5204923632666307148[15] = 0;
   out_5204923632666307148[16] = 0;
   out_5204923632666307148[17] = 0;
}
void h_30(double *state, double *unused, double *out_4841703393452796157) {
   out_4841703393452796157[0] = state[4];
}
void H_30(double *state, double *unused, double *out_513941075153558955) {
   out_513941075153558955[0] = 0;
   out_513941075153558955[1] = 0;
   out_513941075153558955[2] = 0;
   out_513941075153558955[3] = 0;
   out_513941075153558955[4] = 1;
   out_513941075153558955[5] = 0;
   out_513941075153558955[6] = 0;
   out_513941075153558955[7] = 0;
   out_513941075153558955[8] = 0;
}
void h_26(double *state, double *unused, double *out_6009447194528937894) {
   out_6009447194528937894[0] = state[7];
}
void H_26(double *state, double *unused, double *out_6773777352534863806) {
   out_6773777352534863806[0] = 0;
   out_6773777352534863806[1] = 0;
   out_6773777352534863806[2] = 0;
   out_6773777352534863806[3] = 0;
   out_6773777352534863806[4] = 0;
   out_6773777352534863806[5] = 0;
   out_6773777352534863806[6] = 0;
   out_6773777352534863806[7] = 1;
   out_6773777352534863806[8] = 0;
}
void h_27(double *state, double *unused, double *out_8524653288642085483) {
   out_8524653288642085483[0] = state[3];
}
void H_27(double *state, double *unused, double *out_1709652996030384262) {
   out_1709652996030384262[0] = 0;
   out_1709652996030384262[1] = 0;
   out_1709652996030384262[2] = 0;
   out_1709652996030384262[3] = 1;
   out_1709652996030384262[4] = 0;
   out_1709652996030384262[5] = 0;
   out_1709652996030384262[6] = 0;
   out_1709652996030384262[7] = 0;
   out_1709652996030384262[8] = 0;
}
void h_29(double *state, double *unused, double *out_3754976745096331830) {
   out_3754976745096331830[0] = state[1];
}
void H_29(double *state, double *unused, double *out_3709730839166771) {
   out_3709730839166771[0] = 0;
   out_3709730839166771[1] = 1;
   out_3709730839166771[2] = 0;
   out_3709730839166771[3] = 0;
   out_3709730839166771[4] = 0;
   out_3709730839166771[5] = 0;
   out_3709730839166771[6] = 0;
   out_3709730839166771[7] = 0;
   out_3709730839166771[8] = 0;
}
void h_28(double *state, double *unused, double *out_3522980020981239838) {
   out_3522980020981239838[0] = state[0];
}
void H_28(double *state, double *unused, double *out_5086108747908697345) {
   out_5086108747908697345[0] = 1;
   out_5086108747908697345[1] = 0;
   out_5086108747908697345[2] = 0;
   out_5086108747908697345[3] = 0;
   out_5086108747908697345[4] = 0;
   out_5086108747908697345[5] = 0;
   out_5086108747908697345[6] = 0;
   out_5086108747908697345[7] = 0;
   out_5086108747908697345[8] = 0;
}
void h_31(double *state, double *unused, double *out_5383574061277521356) {
   out_5383574061277521356[0] = state[8];
}
void H_31(double *state, double *unused, double *out_3001628071783847154) {
   out_3001628071783847154[0] = 0;
   out_3001628071783847154[1] = 0;
   out_3001628071783847154[2] = 0;
   out_3001628071783847154[3] = 0;
   out_3001628071783847154[4] = 0;
   out_3001628071783847154[5] = 0;
   out_3001628071783847154[6] = 0;
   out_3001628071783847154[7] = 0;
   out_3001628071783847154[8] = 1;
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
void car_err_fun(double *nom_x, double *delta_x, double *out_9203455608295346228) {
  err_fun(nom_x, delta_x, out_9203455608295346228);
}
void car_inv_err_fun(double *nom_x, double *true_x, double *out_7541001044486577838) {
  inv_err_fun(nom_x, true_x, out_7541001044486577838);
}
void car_H_mod_fun(double *state, double *out_6939287099313423917) {
  H_mod_fun(state, out_6939287099313423917);
}
void car_f_fun(double *state, double dt, double *out_4836570190732584335) {
  f_fun(state,  dt, out_4836570190732584335);
}
void car_F_fun(double *state, double dt, double *out_7776537442951440687) {
  F_fun(state,  dt, out_7776537442951440687);
}
void car_h_25(double *state, double *unused, double *out_3680625860721364218) {
  h_25(state, unused, out_3680625860721364218);
}
void car_H_25(double *state, double *unused, double *out_3032274033660807582) {
  H_25(state, unused, out_3032274033660807582);
}
void car_h_24(double *state, double *unused, double *out_1969106402713646355) {
  h_24(state, unused, out_1969106402713646355);
}
void car_H_24(double *state, double *unused, double *out_5204923632666307148) {
  H_24(state, unused, out_5204923632666307148);
}
void car_h_30(double *state, double *unused, double *out_4841703393452796157) {
  h_30(state, unused, out_4841703393452796157);
}
void car_H_30(double *state, double *unused, double *out_513941075153558955) {
  H_30(state, unused, out_513941075153558955);
}
void car_h_26(double *state, double *unused, double *out_6009447194528937894) {
  h_26(state, unused, out_6009447194528937894);
}
void car_H_26(double *state, double *unused, double *out_6773777352534863806) {
  H_26(state, unused, out_6773777352534863806);
}
void car_h_27(double *state, double *unused, double *out_8524653288642085483) {
  h_27(state, unused, out_8524653288642085483);
}
void car_H_27(double *state, double *unused, double *out_1709652996030384262) {
  H_27(state, unused, out_1709652996030384262);
}
void car_h_29(double *state, double *unused, double *out_3754976745096331830) {
  h_29(state, unused, out_3754976745096331830);
}
void car_H_29(double *state, double *unused, double *out_3709730839166771) {
  H_29(state, unused, out_3709730839166771);
}
void car_h_28(double *state, double *unused, double *out_3522980020981239838) {
  h_28(state, unused, out_3522980020981239838);
}
void car_H_28(double *state, double *unused, double *out_5086108747908697345) {
  H_28(state, unused, out_5086108747908697345);
}
void car_h_31(double *state, double *unused, double *out_5383574061277521356) {
  h_31(state, unused, out_5383574061277521356);
}
void car_H_31(double *state, double *unused, double *out_3001628071783847154) {
  H_31(state, unused, out_3001628071783847154);
}
void car_predict(double *in_x, double *in_P, double *in_Q, double dt) {
  predict(in_x, in_P, in_Q, dt);
}
void car_set_mass(double x) {
  set_mass(x);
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
    { "mass", car_set_mass },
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
