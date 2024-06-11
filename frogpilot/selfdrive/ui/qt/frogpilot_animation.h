#pragma once

#include <vector>

#include <QImage>
#include <QPainter>
#include <QVector>

class FrogPilotAnimation {
public:
  explicit FrogPilotAnimation(const QString &path);

  void draw(QPainter &p, int frame, int x, int y, bool mirrored = false);

  bool animated = false;

  int height = 0;
  int plays = 0;
  int width = 0;

  double play_frames = 0.0;

private:
  struct Picture {
    double end_frame = 0.0;

    QByteArray packed_rows;

    QRect rect;
  };

  void addPicture(const QByteArray &packed_rows, const QRect &rect);

  bool unpacked_mirrored = false;

  int unpacked_index = -1;

  QByteArray rows;

  QVector<QRgb> colors;

  std::vector<Picture> pictures;

  QImage image;
};
