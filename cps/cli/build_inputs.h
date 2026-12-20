// File-based inputs of `anytone-cli build` that are not plain CsvList imports. Everything is resolved by name.
#pragma once
#include <QHash>
#include <QString>

namespace BuildInputs {
// Scan list CSV. Required columns: "Scan List Name,Member,Member RX Frequency,Member TX Frequency" (members joined by '|').
// Optional: "Priority Channel 1","Priority Channel 2" (member name, "Selected" or "Off"), "Revert Channel",
// "Dwell Time","Look Back Time A","Look Back Time B","Dropout Delay" (seconds, as the CPS lists them).
bool importScanLists(const QString &path);

// Which radio id / receive group (by name) every channel pointed to before a list was replaced.
struct ListNames {
    QHash<int, QString> radioId, rxGroup;
    QString roamingZone;
};
ListNames captureListNames();
// Re-point channels that were not rewritten from CSV at the same-named entry of the replaced lists.
bool restoreListNames(const ListNames &before, bool radioIdsReplaced, bool rxGroupsReplaced, bool roamingZonesReplaced, bool roamingZoneSetByFile);

// Links "Scan List", "Receive Group List", "Radio ID", "Contact" and "Contact TG/DMR ID" of the channel CSV; error on any miss.
bool resolveChannelLinks();
// Zone CSV "A Channel"/"B Channel" must be members of their zone.
bool checkZoneSelections();
// Digital contact database (stored in the .atd, written to the radio by contacts-tool only).
bool importContacts(const QString &path);
// Broadcast FM receiver list (radio FM menu). CSV header "Name,Frequency" (MHz); Name is kept in the .atd only, the
// D878UVII stores frequencies. At most 100 rows, each 87.5-108.0 MHz, no duplicates. Replaces the whole list.
bool importFmBroadcast(const QString &path);
// Hot keys: CSV "Key,Call,Contact". Key = a hot key slot ("Hot Key 1".."Hot Key 6", "Func Key+0".."Func Key+9", "Func Key+*",
// "Func Key+#"), Call = "Group Call", "Private Call" or "All Call", Contact = name of a talkgroup/contact (must be unique).
// Slots not listed keep the value read from the radio.
bool importHotkeys(const QString &path);
// Prefab SMS texts: one message per line (UTF-8 file, printable ASCII, at most 99 characters, at most 100 lines).
// Replaces the whole list.
bool importSms(const QString &path);
}
