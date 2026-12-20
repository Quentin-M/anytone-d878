// --settings f.json: flat {"group.field": value} patch of the optional/aprs settings models.
#pragma once
#include <QString>
#include <QStringList>

namespace CliSettings {
// Applies the patch, printing "key: old -> new" for every key. Returns false with err set on the first problem
// (unreadable/invalid JSON, unknown key listing valid ones, wrong type, out of range, unresolved name).
bool applyJson(const QString &path, QString &err, QStringList &diff);
// "key=value" for every patchable field, names resolved. Used by dryrun to compare before/after the radio image round trip.
QStringList snapshot();
QStringList validKeys();
}
