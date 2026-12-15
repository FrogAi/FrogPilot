#pragma once
#include "rednose/helpers/ekf.h"
extern "C" {
void pose_update_4(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_10(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_13(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_update_14(double *in_x, double *in_P, double *in_z, double *in_R, double *in_ea);
void pose_err_fun(double *nom_x, double *delta_x, double *out_2264451499323308342);
void pose_inv_err_fun(double *nom_x, double *true_x, double *out_794307928531242526);
void pose_H_mod_fun(double *state, double *out_8706079115651390263);
void pose_f_fun(double *state, double dt, double *out_2271721156664641205);
void pose_F_fun(double *state, double dt, double *out_6353241162681593562);
void pose_h_4(double *state, double *unused, double *out_3670925481762958741);
void pose_H_4(double *state, double *unused, double *out_5968857748214253781);
void pose_h_10(double *state, double *unused, double *out_3138968732099247931);
void pose_H_10(double *state, double *unused, double *out_2023089790930380716);
void pose_h_13(double *state, double *unused, double *out_9053249679863768891);
void pose_H_13(double *state, double *unused, double *out_8644130862192773811);
void pose_h_14(double *state, double *unused, double *out_4477181417604917305);
void pose_H_14(double *state, double *unused, double *out_9051646180509626077);
void pose_predict(double *in_x, double *in_P, double *in_Q, double dt);
}