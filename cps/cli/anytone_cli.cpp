// anytone-cli: headless codeplug automation (no GUI), same code paths as the desktop app.
//
//   anytone-cli read   <port> <out.atd>                      read the radio (radio data + settings) into a codeplug file
//   anytone-cli peek   <port> <out.bin> <hexaddr:hexlen>...  read-only raw dump of radio memory ranges
//   anytone-cli new    <out.atd>                             factory-default codeplug (for dry runs; prefer `read` for real radios)
//   anytone-cli build  <in.atd> <out.atd> [--clear-channels] [--channels f.csv] [--talkgroups f.csv] [--zones f.csv]
//                      [--scanlists f.csv] [--startup-zone-a NAME] [--startup-channel-a NAME] [--startup-zone-b NAME]
//                      [--startup-channel-b NAME] [--mem-zone-a NAME] [--mem-zone-b NAME] [--priority-zone-a NAME] [--priority-zone-b NAME]
//                      [--radio-ids f.csv] [--rxgroups f.csv] [--roaming-channels f.csv] [--roaming-zones f.csv]
//                      [--settings f.json] [--contacts f.csv] [--fm-broadcast f.csv]
//                      [--hotkeys f.csv] [--sms f.txt]   (formats: .agents/skills/anytone-codeplug/SKILL.md)
//   FM broadcast CSV: header "Name,Frequency" (MHz, 87.5-108.0, max 100 rows): the radio's broadcast receiver list
//   hotkeys CSV: header "Key,Call,Contact" (Key "Hot Key 1".."Func Key+#", Call "Group Call"|"Private Call"|"All Call", Contact a talkgroup name); other slots stay as read
//   sms file: one prefab SMS per line, printable ASCII, max 99 characters, max 100 lines
//   friends CSV: header "Name,DMR ID"; --friends makes exactly these private-call contacts the friend list
//   scan list CSV: header "Scan List Name,Member,Member RX Frequency,Member TX Frequency", members/frequencies joined by '|'
//   (members are matched by name + RX + TX like zones, never by slot number, so channel slots can move freely)
//   anytone-cli dryrun <in.atd> [--dump image.bin]           encode the codeplug into an in-memory radio image, decode it back, print a summary
//   anytone-cli write  <port> <in.atd> --yes                 write radio data (NOT digital contacts, images)
//   anytone-cli ports                                        serial ports with their USB vendor:product id
//   anytone-cli firmware check <pkg.spi>                     read a firmware package and check it, touches nothing
//   anytone-cli firmware probe <port>                        radio in update mode (PTT + PF3 at power on): ask who it is, writes nothing
//   anytone-cli firmware flash <port> <pkg.spi> --yes        check the package and the radio, then write the firmware (cps/README.md)
//
// Safe workflow: read -> build -> dryrun -> write. `build` starts from a codeplug read from the radio so
// every setting you do not touch is written back unchanged.
#include <QCoreApplication>
#include <QFile>
#include <QXmlStreamReader>
#include <QXmlStreamWriter>
#include <QDebug>
#include <QMap>
#include <QRegularExpression>
#include <QSet>
#include <QTextStream>
#define OUT QTextStream(stdout)
#include "device.h"
#include "csv.h"
#include "firmware_command.h"
#include "memory/optional_settings.h"
#include "build_inputs.h"
#include "codeplug_snapshot.h"
#include "settings_patch.h"
#include "memory/friends.h"
#include "memory/hotkey.h"
#include "memory/prefabricated_sms.h"

using namespace Anytone;

static const char *kModel = "ID878UV2", *kFw = "V101";

class MemDevice : public Device {
public:
    QByteArray image = QByteArray(0x8000000, char(0xff));
    QByteArray readMemoryAddress(int a, int l) override { return image.mid(a, l); }
    void writeMemoryAddress(int a, QByteArray d) override { image.replace(a, d.size(), d); }
    std::vector<QString> readDeviceInfo() override { return {QString(kModel), QString(kFw)}; }
};

static bool loadAtd(const QString &path){
    Memory::radio_model = RadioModel::D878UVII_FW400;
    Memory::init();
    Memory::initDigitalContacts();
    QFile f(path);
    if(!f.open(QIODevice::ReadOnly)){ qCritical() << "cannot open" << path; return false; }
    QXmlStreamReader xml(&f);
    Memory::loadData(xml);
    Memory::radio_model = RadioModel::D878UVII_FW400;
    if(xml.hasError()){ qCritical() << "XML error:" << xml.errorString(); return false; }
    return true;
}
static bool saveAtd(const QString &path){
    QFile f(path);
    if(!f.open(QIODevice::WriteOnly | QIODevice::Truncate)){ qCritical() << "cannot write" << path; return false; }
    QXmlStreamWriter xml(&f);
    xml.setAutoFormatting(true);
    Memory::saveData(xml);
    return true;
}
static int usedChannels(){ int n = 0; for(Channel *c : Memory::channels) if(c->rx_frequency > 0) n++; return n; }
static int usedZones(){ int n = 0; for(Zone *z : Memory::zones) if(!z->name.isEmpty()) n++; return n; }
static void summary(){
    OUT << QString("channels: %1  zones: %2  talkgroups: %3\n").arg(usedChannels()).arg(usedZones()).arg(Memory::talkgroups.size());
    for(Zone *z : Memory::zones) if(!z->name.isEmpty())
        OUT << QString("  zone '%1': %2 channels\n").arg(z->name).arg(z->channels.size());
}
static QString arg(const QStringList &a, const QString &flag){
    int i = a.indexOf(flag);
    return (i >= 0 && i + 1 < a.size()) ? a.at(i + 1) : QString();
}


static int zoneIndex(const QString &name){
    for(int i = 0; i < Memory::zones.size(); i++) if(Memory::zones[i]->name == name) return i;
    return -1;
}
// Startup / memory / priority zone and channel settings by NAME. Channel is a member of the chosen zone.
static bool applySettings(const QStringList &a){
    OptionalSettings *o = Memory::optional_settings;
    bool ok = true;
    auto zoneOpt = [&](const QString &flag, uint8_t &dst){
        const QString n = arg(a, flag); if(n.isEmpty()) return;
        int z = zoneIndex(n); if(z < 0){ qCritical().noquote() << flag << ": unknown zone" << n; ok = false; return; }
        dst = z;
    };
    auto chanOpt = [&](const QString &flag, uint8_t zone_idx, uint8_t &dst){
        const QString n = arg(a, flag); if(n.isEmpty()) return;
        Zone *z = zone_idx < Memory::zones.size() ? Memory::zones[zone_idx] : nullptr;
        int k = -1;
        if(z) for(int i = 0; i < z->channels.size(); i++) if(z->channels[i]->name == n){ k = i; break; }
        if(k < 0){ qCritical().noquote() << flag << ": channel" << n << "is not a member of the selected zone"; ok = false; return; }
        dst = k;
    };
    zoneOpt("--startup-zone-a", o->startup_zone_a);   zoneOpt("--startup-zone-b", o->startup_zone_b);
    chanOpt("--startup-channel-a", o->startup_zone_a, o->startup_channel_a);
    chanOpt("--startup-channel-b", o->startup_zone_b, o->startup_channel_b);
    zoneOpt("--mem-zone-a", o->mem_zone_a);           zoneOpt("--mem-zone-b", o->mem_zone_b);
    zoneOpt("--priority-zone-a", o->priority_zone_a); zoneOpt("--priority-zone-b", o->priority_zone_b);
    if(!arg(a, "--startup-zone-a").isEmpty() || !arg(a, "--startup-zone-b").isEmpty()) o->default_startup_channel = 1;
    return ok;
}

// --friends f.csv ("Name,DMR ID"): the friend list is the Call Alert bit 4 of digital contacts (see memory/friends.h).
static bool importFriends(const QString &path){
    QFile f(path);
    if(!f.open(QIODevice::ReadOnly)){ qCritical() << "cannot open" << path; return false; }
    QList<Friends::Entry> entries; QString err;
    if(!Friends::parseCsv(f.readAll(), entries, err) || !Friends::apply(Memory::digital_contacts, entries, err)){ qCritical().noquote() << err; return false; }
    OUT << QString("friends: %1\n").arg(entries.size());
    return true;
}
static QSet<QString> friendSet(){
    QSet<QString> s;
    for(DigitalContact *c : Memory::digital_contacts) if(Friends::isFriend(*c)) s.insert(QString("%1|%2").arg(c->radio_id).arg(c->name));
    return s;
}
// Decode the contacts that dryrun encoded into its image; require the same friend list.
static bool friendsRoundTrip(MemDevice &d, const QSet<QString> &want){
    if(want.isEmpty()) return true;
    Memory::initDigitalContacts();
    d.readDigitalContacts();
    const QSet<QString> got = friendSet();
    OUT << QString("friends after round trip: %1 (expected %2)\n").arg(got.size()).arg(want.size());
    return got == want;
}

int main(int argc, char **argv){
    QCoreApplication app(argc, argv);
    const QStringList a = app.arguments().mid(1);
    if(a.isEmpty()){ qCritical() << "usage: anytone-cli read|build|dryrun|write|ports|firmware ... (see source header)"; return 2; }
    const QString cmd = a[0];

    if(cmd == "ports" && a.size() == 1) return portsCommand();
    if(cmd == "firmware") return firmwareCommand(a);

    if(cmd == "read" && a.size() >= 3){
        SerialDevice d;
        if(!d.connect(a[1])){ qCritical() << "cannot connect to" << a[1]; return 1; }
        const auto info = d.readDeviceInfo();
        if(info.size() < 2 || info[0] != kModel || info[1] != kFw){ qCritical() << "unsupported radio/firmware"; d.endProgMode(); return 1; }
        Memory::radio_model = RadioModel::D878UVII_FW400;
        d.readOtherData();
        d.endProgMode();
        summary();
        return saveAtd(a[2]) ? 0 : 1;
    }
    // Read-only raw dump: peek <port> <out.bin> <hexaddr:hexlen>... writes each range back to back, nothing else.
    if(cmd == "peek" && a.size() >= 4){
        QList<QPair<int, int>> ranges;
        for(const QString &r : a.mid(3)){
            bool ok1 = false, ok2 = false;
            const QStringList p = r.split(':');
            const int addr = p.value(0).toInt(&ok1, 16), len = p.value(1).toInt(&ok2, 16);
            if(p.size() != 2 || !ok1 || !ok2 || len <= 0 || len > 0x10000 || addr % 0x10 || len % 0x10){
                qCritical().noquote() << "bad range" << r << "(want hexaddr:hexlen, 16-byte aligned, len <= 10000)"; return 2;
            }
            ranges.append({addr, len});
        }
        QFile out(a[2]);
        if(!out.open(QIODevice::WriteOnly)){ qCritical() << "cannot write" << a[2]; return 1; }
        SerialDevice d;
        if(!d.connect(a[1])){ qCritical() << "cannot connect to" << a[1]; return 1; }
        const auto info = d.readDeviceInfo();
        if(info.size() < 2 || info[0] != kModel || info[1] != kFw){ qCritical() << "unsupported radio/firmware"; d.endProgMode(); return 1; }
        for(const auto &r : ranges){
            const QByteArray b = d.readMemory(r.first, r.second);
            if(b.size() != r.second){ qCritical() << "short read at" << QString::number(r.first, 16); d.endProgMode(); return 1; }
            out.write(b);
        }
        d.endProgMode();
        OUT << "peek finished\n";
        return 0;
    }
    if(cmd == "new" && a.size() >= 2){
        Memory::radio_model = RadioModel::D878UVII_FW400;
        Memory::init(); Memory::initDigitalContacts(); Memory::setDefaults();
        return saveAtd(a[1]) ? 0 : 1;
    }
    if(cmd == "build" && a.size() >= 3){
        if(!loadAtd(a[1])) return 1;
        if(a.contains("--clear-channels")){
            for(Channel *c : Memory::channels) c->clear();
            for(Zone *z : Memory::zones){ z->name.clear(); z->channels.clear(); z->temp_member_channels.clear(); z->temp_member_channel_idxs.clear(); z->hide = false; }
        }
        // order matters: talkgroups -> channels -> zones (zones link to channels by name + frequencies)
        const auto names = BuildInputs::captureListNames();
        QMap<CsvList::ListType, QString> m;
        if(!arg(a, "--talkgroups").isEmpty()) m[CsvList::TalkGroups] = arg(a, "--talkgroups");
        if(!arg(a, "--channels").isEmpty())   m[CsvList::Channel] = arg(a, "--channels");
        if(!arg(a, "--zones").isEmpty())      m[CsvList::Zone] = arg(a, "--zones");
        if(!arg(a, "--radio-ids").isEmpty())  m[CsvList::RadioIdList] = arg(a, "--radio-ids");
        if(!arg(a, "--rxgroups").isEmpty())   m[CsvList::ReceiveGroupCallList] = arg(a, "--rxgroups");
        if(!arg(a, "--roaming-channels").isEmpty()) m[CsvList::RoamingChannel] = arg(a, "--roaming-channels");
        if(!arg(a, "--roaming-zones").isEmpty())    m[CsvList::RoamingZone] = arg(a, "--roaming-zones");
        CsvList csv(m);
        if(!csv.load()){ qCritical() << "CSV import failed"; return 1; }
        if(!arg(a, "--scanlists").isEmpty()){
            if(!BuildInputs::importScanLists(arg(a, "--scanlists"))) return 1;
            Memory::linkReferences();
        }
        if(!arg(a, "--channels").isEmpty() && !BuildInputs::resolveChannelLinks()) return 1;
        if(!arg(a, "--zones").isEmpty() && !BuildInputs::checkZoneSelections()) return 1;
        QString settingsErr; QStringList settingsDiff;
        if(!arg(a, "--settings").isEmpty()){
            if(!CliSettings::applyJson(arg(a, "--settings"), settingsErr, settingsDiff)){ qCritical().noquote() << "--settings:" << settingsErr; return 1; }
            for(const QString &d : settingsDiff) OUT << "setting " << d << "\n";
        }
        const bool zoneFromFile = !settingsDiff.filter(QRegularExpression("^optional\\.roaming_zone:")).isEmpty();
        if(!BuildInputs::restoreListNames(names, !arg(a, "--radio-ids").isEmpty(), !arg(a, "--rxgroups").isEmpty(), !arg(a, "--roaming-zones").isEmpty(), zoneFromFile)) return 1;
        if(!arg(a, "--contacts").isEmpty()){
            if(!BuildInputs::importContacts(arg(a, "--contacts"))) return 1;
            int n = 0; for(DigitalContact *c : Memory::digital_contacts) if(c->radio_id) n++;
            OUT << QString("contacts: %1 (stored in the .atd; `write` does not send them, use contacts-tool)\n").arg(n);
        }
        if(!arg(a, "--fm-broadcast").isEmpty()){
            if(!BuildInputs::importFmBroadcast(arg(a, "--fm-broadcast"))) return 1;
            int n = 0; for(int i = 0; i < 100; i++) if(Memory::fm_channels.at(i)->frequency > 0) n++;
            OUT << QString("fm broadcast channels: %1\n").arg(n);
        }
        if(!arg(a, "--sms").isEmpty()){
            if(!BuildInputs::importSms(arg(a, "--sms"))) return 1;
            int n = 0; for(PrefabricatedSms *m : Memory::prefabricated_sms_list) if(!m->text.isEmpty()) n++;
            OUT << QString("prefab sms: %1\n").arg(n);
        }
        if(!arg(a, "--hotkeys").isEmpty() && !BuildInputs::importHotkeys(arg(a, "--hotkeys"))) return 1;
        if(!applySettings(a)) return 1;
        if(!arg(a, "--friends").isEmpty() && !importFriends(arg(a, "--friends"))) return 1;
        summary();
        return saveAtd(a[2]) ? 0 : 1;
    }
    if(cmd == "dryrun" && a.size() >= 2){
        if(!loadAtd(a[1])) return 1;
        const int ch = usedChannels(), zn = usedZones();
        const QSet<QString> friendsWant = friendSet();
        const QStringList fieldsBefore = CodeplugSnapshot::take();
        MemDevice d;
        d.writeOtherData();
        if(!friendsWant.isEmpty()) d.writeDigitalContacts();
        if(!arg(a, "--dump").isEmpty()){
            QFile f(arg(a, "--dump"));
            if(f.open(QIODevice::WriteOnly)){ f.write(d.image); }
        }
        Memory::init(); Memory::initDigitalContacts();
        Memory::radio_model = RadioModel::D878UVII_FW400;
        d.readOtherData();
        OUT << "after encode+decode round trip:\n";
        summary();
        const QStringList fieldsAfter = CodeplugSnapshot::take();
        bool fieldsOk = true;
        for(const QString &l : fieldsBefore) if(!fieldsAfter.contains(l)){ OUT << "DROPPED  " << l << "\n"; fieldsOk = false; }
        for(const QString &l : fieldsAfter) if(!fieldsBefore.contains(l)){ OUT << "CHANGED  " << l << "\n"; fieldsOk = false; }
        if(a.contains("--fields")) for(const QString &l : fieldsAfter) OUT << "field " << l << "\n";
        const bool ok = fieldsOk && usedChannels() == ch && usedZones() == zn && friendsRoundTrip(d, friendsWant);
        OUT << (ok ? "OK: channels, zones, lists and settings survive the round trip\n" : "MISMATCH after round trip\n");
        return ok ? 0 : 1;
    }
    if(cmd == "write" && a.size() >= 3){
        if(!a.contains("--yes")){ qCritical() << "refusing to write without --yes"; return 2; }
        if(!loadAtd(a[2])) return 1;
        if(usedChannels() == 0){ qCritical() << "refusing: codeplug has no channels"; return 2; }
        SerialDevice d;
        if(!d.connect(a[1])){ qCritical() << "cannot connect to" << a[1]; return 1; }
        const auto info = d.readDeviceInfo();
        if(info.size() < 2 || info[0] != kModel || info[1] != kFw){ qCritical() << "unsupported radio/firmware"; d.endProgMode(); return 1; }
        d.writeOtherData();
        d.endProgMode();
        OUT << "write finished\n";
        return 0;
    }
    qCritical() << "bad arguments";
    return 2;
}
