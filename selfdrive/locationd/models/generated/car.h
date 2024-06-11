#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void car_update_25(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_24(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_30(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_26(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_27(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_29(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_28(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_update_31(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void car_err_fun(double *nom_x, double *delta_x, double *out_9203455608295346228);
void car_inv_err_fun(double *nom_x, double *true_x, double *out_7541001044486577838);
void car_H_mod_fun(double *state, double *out_6939287099313423917);
void car_f_fun(double *state, double dt, double *out_4836570190732584335);
void car_F_fun(double *state, double dt, double *out_7776537442951440687);
void car_h_25(double *state, double *unused, double *out_3680625860721364218);
void car_H_25(double *state, double *unused, double *out_3032274033660807582);
void car_h_24(double *state, double *unused, double *out_1969106402713646355);
void car_H_24(double *state, double *unused, double *out_5204923632666307148);
void car_h_30(double *state, double *unused, double *out_4841703393452796157);
void car_H_30(double *state, double *unused, double *out_513941075153558955);
void car_h_26(double *state, double *unused, double *out_6009447194528937894);
void car_H_26(double *state, double *unused, double *out_6773777352534863806);
void car_h_27(double *state, double *unused, double *out_8524653288642085483);
void car_H_27(double *state, double *unused, double *out_1709652996030384262);
void car_h_29(double *state, double *unused, double *out_3754976745096331830);
void car_H_29(double *state, double *unused, double *out_3709730839166771);
void car_h_28(double *state, double *unused, double *out_3522980020981239838);
void car_H_28(double *state, double *unused, double *out_5086108747908697345);
void car_h_31(double *state, double *unused, double *out_5383574061277521356);
void car_H_31(double *state, double *unused, double *out_3001628071783847154);
void car_predict(double *in_x, double *in_P, double *in_Q, double dt);
void car_set_mass(double x);
void car_set_rotational_inertia(double x);
void car_set_center_to_front(double x);
void car_set_center_to_rear(double x);
void car_set_stiffness_front(double x);
void car_set_stiffness_rear(double x);
}