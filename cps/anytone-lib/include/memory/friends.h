#ifndef ANYTONE_FRIENDS_H
#define ANYTONE_FRIENDS_H

#include <QList>
#include <QString>
#include <QVector>
#include "digital_contact.h"

// The official CPS "Friends List" is not a separate table in the radio: a friend is a digital
// contact whose Call Alert byte (record offset 5) has bit 4 set; bits 0-3 are the ring/online alert.
// Sources: qdmr D868UVCallsignDB friendFlag = byte 5 bit 4; reald/anytone-flash-tools at-d878uv_memory.md.
namespace Anytone::Friends {
    constexpr uint8_t FLAG = 0x10;

    struct Entry {
        QString name;
        uint32_t radio_id = 0;
    };

    inline bool isFriend(const DigitalContact &c){ return c.radio_id > 0 && (c.call_alert & FLAG); }
    int count(const QVector<DigitalContact*> &contacts);

    // Parse "Name,DMR ID" CSV (header required, quotes allowed). Returns false and sets error on bad input.
    bool parseCsv(const QByteArray &csv, QList<Entry> &out, QString &error);

    // Make exactly the given entries the friend list: clear every friend flag, set it on the private-call
    // contact with the same DMR ID, and add a new private-call contact (in the first free slot) when the
    // ID is not in the contact list yet. Returns false and sets error if no slot is free.
    bool apply(QVector<DigitalContact*> &contacts, const QList<Entry> &entries, QString &error);
}
#endif
