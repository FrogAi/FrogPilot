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
void car_err_fun(double *nom_x, double *delta_x, double *out_1575268965855262181);
void car_inv_err_fun(double *nom_x, double *true_x, double *out_3238151419928380429);
void car_H_mod_fun(double *state, double *out_4848976732185714028);
void car_f_fun(double *state, double dt, double *out_6846164785649407539);
void car_F_fun(double *state, double dt, double *out_7772111829331982749);
void car_h_25(double *state, double *unused, double *out_553448128809687269);
void car_H_25(double *state, double *unused, double *out_5615424494267921277);
void car_h_24(double *state, double *unused, double *out_3366397800712945100);
void car_H_24(double *state, double *unused, double *out_2231929516606100785);
void car_h_30(double *state, double *unused, double *out_8086429347908854615);
void car_H_30(double *state, double *unused, double *out_8303623249314022141);
void car_h_26(double *state, double *unused, double *out_8689745232585332132);
void car_H_26(double *state, double *unused, double *out_9089816260567574115);
void car_h_27(double *state, double *unused, double *out_9141610810614528677);
void car_H_27(double *state, double *unused, double *out_6128859937513597230);
void car_h_29(double *state, double *unused, double *out_9029939200810517050);
void car_H_29(double *state, double *unused, double *out_8813854593628414325);
void car_h_28(double *state, double *unused, double *out_6537205489805831026);
void car_H_28(double *state, double *unused, double *out_3731455576558883751);
void car_h_31(double *state, double *unused, double *out_278254066525181380);
void car_H_31(double *state, double *unused, double *out_8463608158334222639);
void car_predict(double *in_x, double *in_P, double *in_Q, double dt);
void car_set_rotational_inertia(double x);
void car_set_center_to_front(double x);
void car_set_center_to_rear(double x);
void car_set_stiffness_front(double x);
void car_set_stiffness_rear(double x);
}