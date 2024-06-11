#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void live_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_update_9(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_update_12(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_update_35(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_update_32(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_update_33(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void live_H(double *in_vec, double *out_9087896227306007764);
void live_err_fun(double *nom_x, double *delta_x, double *out_5260132398166566776);
void live_inv_err_fun(double *nom_x, double *true_x, double *out_2484503926117446076);
void live_H_mod_fun(double *state, double *out_6481726777767921969);
void live_f_fun(double *state, double dt, double *out_5769700056121388430);
void live_F_fun(double *state, double dt, double *out_5524251691407043907);
void live_h_4(double *state, double *unused, double *out_4400639192977209702);
void live_H_4(double *state, double *unused, double *out_448797913671441502);
void live_h_9(double *state, double *unused, double *out_8513125489933039554);
void live_H_9(double *state, double *unused, double *out_7736016848935888972);
void live_h_10(double *state, double *unused, double *out_864508898815491667);
void live_H_10(double *state, double *unused, double *out_8884148556655787246);
void live_h_12(double *state, double *unused, double *out_2161195617755242669);
void live_H_12(double *state, double *unused, double *out_1069896938719035169);
void live_h_35(double *state, double *unused, double *out_237738650639804268);
void live_H_35(double *state, double *unused, double *out_3815459971044048878);
void live_h_32(double *state, double *unused, double *out_8622025045626926533);
void live_H_32(double *state, double *unused, double *out_4037410474043487184);
void live_h_13(double *state, double *unused, double *out_3314980194499304841);
void live_H_13(double *state, double *unused, double *out_1345078489688634379);
void live_h_14(double *state, double *unused, double *out_8513125489933039554);
void live_H_14(double *state, double *unused, double *out_7736016848935888972);
void live_h_33(double *state, double *unused, double *out_4570647071952214898);
void live_H_33(double *state, double *unused, double *out_6966016975682906482);
void live_predict(double *in_x, double *in_P, double *in_Q, double dt);
}