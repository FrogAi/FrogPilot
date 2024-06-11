#include "frogpilot/selfdrive/ui/qt/frogpilot_animation.h"

#include <cmath>

#include <QDataStream>
#include <QFile>

#include "selfdrive/ui/ui.h"

FrogPilotAnimation::FrogPilotAnimation(const QString &path) : colors(256, qRgb(255, 255, 255)) {
  QRect rect;

  QFile file(path);
  file.open(QIODevice::ReadOnly);
  file.skip(8);

  QDataStream chunks(&file);

  while (!file.atEnd()) {
    int length = 0;
    chunks >> length;

    const QByteArray kind = file.read(4);
    const QByteArray data = file.read(length);
    file.skip(4);

    QDataStream fields(data);

    if (kind == "acTL") {
      animated = true;

      fields.skipRawData(4);
      fields >> plays;
    } else if (kind == "fcTL") {
      int picture_height, picture_width, x, y;
      quint16 denominator, numerator;

      fields.skipRawData(4);
      fields >> picture_width >> picture_height >> x >> y >> numerator >> denominator;

      play_frames += static_cast<double>(numerator * UI_FREQ) / denominator;
      rect = QRect(x, y, picture_width, picture_height);
    } else if (kind == "fdAT") {
      addPicture(data.mid(4), rect);
    } else if (kind == "IDAT" && !animated) {
      addPicture(data, rect);
    } else if (kind == "IHDR") {
      fields >> width >> height;

      rect = QRect(0, 0, width, height);
    } else if (kind == "PLTE") {
      for (int i = 0; i < length / 3; i++) {
        quint8 blue, green, red;
        fields >> red >> green >> blue;

        colors[i] = qRgb(red, green, blue);
      }
    } else if (kind == "tRNS") {
      for (int i = 0; i < length; i++) {
        quint8 alpha;
        fields >> alpha;

        colors[i] = qRgba(qRed(colors[i]), qGreen(colors[i]), qBlue(colors[i]), alpha);
      }
    }
  }
}

void FrogPilotAnimation::draw(QPainter &p, int frame, int x, int y, bool mirrored) {
  int index = 0;

  if (animated) {
    const double play_frame = std::fmod(frame, play_frames);

    while (play_frame >= pictures[index].end_frame) {
      index++;
    }
  }

  const QRect &rect = pictures[index].rect;

  if (index != unpacked_index || mirrored != unpacked_mirrored) {
    rows = qUncompress(pictures[index].packed_rows);

    // Each row starts with a byte that isn't part of the picture
    image = QImage(reinterpret_cast<uchar *>(rows.data()) + 1, rect.width(), rect.height(), rect.width() + 1, QImage::Format_Indexed8);

    if (mirrored) {
      image = image.mirrored(true, false);
    }

    image.setColorTable(colors);

    unpacked_index = index;
    unpacked_mirrored = mirrored;
  }

  if (mirrored) {
    x += width - rect.x() - rect.width();
  } else {
    x += rect.x();
  }

  p.drawImage(x, y + rect.y(), image);
}

void FrogPilotAnimation::addPicture(const QByteArray &packed_rows, const QRect &rect) {
  // qUncompress reads the unpacked size in front of the data
  QByteArray sized_rows;
  QDataStream(&sized_rows, QIODevice::WriteOnly) << (rect.width() + 1) * rect.height();

  pictures.push_back({play_frames, sized_rows + packed_rows, rect});
}
