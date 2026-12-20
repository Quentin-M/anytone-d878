#include "settings_patch.h"
#include <QFile>
#include <QJsonDocument>
#include <QJsonObject>
#include <QJsonValue>
#include <QMap>
#include <QSet>
#include <functional>
#include <QRegularExpression>
#include "constants.h"
#include "memory/anytone_memory.h"
#include "memory/optional_settings.h"
#include "memory/aprs_settings.h"
#include "memory/channel.h"
#include "memory/zone.h"
#include "memory/roaming_zone.h"

using namespace Anytone;

namespace {
enum class Kind { U8, U16, U32, INT, DBL, BOOL, STR, BYTES14 };
struct Field { QString key; Kind kind; void *ptr; };

// The model pointers change on Memory::init(), so the registry is rebuilt per call.
// Fields that share radio bytes with another field of the same model: the image keeps only one of them.
// aprs.dcs spans the two interval bytes after it; auto_shutdown_type is decoded from the gps_positioning byte (0x3f).
const QSet<QString> &aliasedBytes(){
    static const QSet<QString> s = {"aprs.dcs", "optional.auto_shutdown_type"};
    return s;
}

QVector<Field> registry(){
    QVector<Field> v;
#define FIELD(g, k, n) if(!aliasedBytes().contains(QStringLiteral(#g "." #n))) v.push_back({QStringLiteral(#g "." #n), Kind::k, &Memory::g##_settings->n});
#include "settings_fields.inc"
#undef FIELD
    v.push_back({"optional.poweron_display_1", Kind::BYTES14, &Memory::optional_settings->poweron_display_1});
    v.push_back({"optional.poweron_display_2", Kind::BYTES14, &Memory::optional_settings->poweron_display_2});
    // On, the radio transmits and matches calls with the Master ID on every digital channel, ignoring each channel's radio ID.
    v.push_back({"master_id.used", Kind::BOOL, &Memory::master_radio_id->used});
    return v;
}

// gps.* groups the GPS/ranging fields of the optional settings under one name.
const QMap<QString, QString> &aliases(){
    static const QMap<QString, QString> m = {
        {"gps.power", "optional.gps_power"}, {"gps.positioning", "optional.gps_positioning"},
        {"gps.interval", "optional.ranging_interval"}, {"gps.mode", "optional.gps_mode"},
        {"gps.roaming", "optional.gps_roaming"}, {"gps.time_zone", "optional.time_zone"},
        {"gps.distance_unit", "optional.distance_unit"}, {"gps.startup_test", "optional.startup_gps_test"},
        {"gps.template_information", "optional.gps_template_information"},
        {"gps.information_char", "optional.gps_information_char"},
    };
    return m;
}

const QMap<QString, const QStringList *> &enumNames(){
    static const QMap<QString, const QStringList *> m = {
        {"optional.vf_mr_a", &Constants::VF_MR}, {"optional.vf_mr_b", &Constants::VF_MR},
        {"optional.sms_format", &Constants::SMS_FORMAT}, {"optional.gps_mode", &Constants::GPS_MODE},
        {"optional.auto_roaming_start_condition", &Constants::AUTO_ROAMING_START_CONDITION},
        {"optional.repeater_out_of_range_notify", &Constants::REPEATER_OUT_OF_RANGE_NOTIFY},
        {"optional.distance_unit", &Constants::DISTANCE_UNIT}, {"optional.poweron_interface", &Constants::POWERON_INTERFACE},
    };
    return m;
}

QString slotSuffix(const QString &key, const QString &prefix){
    return key.startsWith(prefix) ? key.mid(prefix.size()) : QString();
}
bool isDigitalReport(const QString &key, const QString &what){
    const QString n = slotSuffix(key, "aprs.digital_report_" + what + "_");
    return n.size() == 1 && n[0] >= '1' && n[0] <= '8';
}
bool isZoneKey(const QString &k){ return k == "optional.startup_zone_a" || k == "optional.startup_zone_b" || k == "optional.mem_zone_a" || k == "optional.mem_zone_b"; }
bool isStartupChannel(const QString &k){ return k == "optional.startup_channel_a" || k == "optional.startup_channel_b"; }

qint64 rawValue(const Field &f){
    switch(f.kind){
        case Kind::U8: return *static_cast<uint8_t *>(f.ptr);
        case Kind::U16: return *static_cast<uint16_t *>(f.ptr);
        case Kind::U32: return *static_cast<uint32_t *>(f.ptr);
        case Kind::INT: return *static_cast<int *>(f.ptr);
        case Kind::BOOL: return *static_cast<bool *>(f.ptr);
        default: return 0;
    }
}
void setRaw(const Field &f, qint64 x){
    switch(f.kind){
        case Kind::U8: *static_cast<uint8_t *>(f.ptr) = x; break;
        case Kind::U16: *static_cast<uint16_t *>(f.ptr) = x; break;
        case Kind::U32: *static_cast<uint32_t *>(f.ptr) = x; break;
        case Kind::INT: *static_cast<int *>(f.ptr) = x; break;
        case Kind::BOOL: *static_cast<bool *>(f.ptr) = x != 0; break;
        default: break;
    }
}
bool rangeOf(Kind k, qint64 &lo, qint64 &hi){
    switch(k){
        case Kind::U8: lo = 0; hi = 255; return true;
        case Kind::U16: lo = 0; hi = 65535; return true;
        case Kind::U32: lo = 0; hi = 0xffffffffLL; return true;
        case Kind::INT: lo = -2147483648LL; hi = 2147483647LL; return true;
        case Kind::BOOL: lo = 0; hi = 1; return true;
        default: return false;
    }
}

QString channelLabel(int id){
    if(id == 0x0fa2) return "Current Channel";
    if(id < 0 || id >= Memory::channels.size() || Memory::channels[id]->rx_frequency == 0) return QString("#%1 (empty)").arg(id);
    return QString("#%1 (%2)").arg(id).arg(Memory::channels[id]->name);
}
// Human text of a field value, naming what an index refers to.
QString describe(const Field &f){
    switch(f.kind){
        case Kind::DBL: return QString::number(*static_cast<double *>(f.ptr), 'f', 6);
        case Kind::STR: return "\"" + static_cast<QString *>(f.ptr)->remove(QChar(0)).trimmed() + "\"";
        case Kind::BYTES14: {
            QString s = QString::fromLatin1(*static_cast<QByteArray *>(f.ptr)); const int z = s.indexOf(QChar(0)); if(z >= 0) s.truncate(z);
            return "\"" + s + "\"";
        }
        default: break;
    }
    const qint64 x = rawValue(f);
    if(f.key == "optional.roaming_zone"){
        const bool ok = x < Memory::roaming_zones.size();
        return QString("%1 (%2)").arg(x).arg(ok ? Memory::roaming_zones[x]->name : "?");
    }
    if(isZoneKey(f.key)) return QString("%1 (%2)").arg(x).arg(x < Memory::zones.size() ? Memory::zones[x]->name : "?");
    if(isStartupChannel(f.key)){
        const int zi = f.key.endsWith('a') ? Memory::optional_settings->startup_zone_a : Memory::optional_settings->startup_zone_b;
        const Zone *z = zi < Memory::zones.size() ? Memory::zones[zi] : nullptr;
        return QString("%1 (%2)").arg(x).arg(z && x < z->channels.size() ? z->channels[x]->name : "?");
    }
    if(f.key.startsWith("aprs.digital_report_channel_")) return channelLabel(x);
    if(isDigitalReport(f.key, "slot")) return QString("%1 (%2)").arg(x).arg(x == 0 ? QString("Current Slot") : QString("Slot %1").arg(x));
    if(isDigitalReport(f.key, "call_type")) return QString("%1 (%2)").arg(x).arg(x >= 0 && x < Constants::CALL_TYPE.size() ? Constants::CALL_TYPE[x] : "?");
    const auto e = enumNames().find(f.key);
    if(e != enumNames().end()) return QString("%1 (%2)").arg(x).arg(x < (*e)->size() ? (**e)[x] : "?");
    return QString::number(x);
}
}

namespace CliSettings {

QStringList validKeys(){
    QStringList k;
    for(const Field &f : registry()) k << f.key;
    k << aliases().keys();
    k.sort();
    return k;
}

QStringList snapshot(){
    QStringList out;
    for(const Field &f : registry()) out << f.key + "=" + describe(f);
    return out;
}

static QString unknownKeyError(const QString &key){
    const QStringList all = validKeys();
    const QString group = key.section('.', 0, 0);
    QStringList inGroup;
    for(const QString &k : all) if(k.startsWith(group + ".")) inGroup << k;
    if(inGroup.isEmpty()){
        QSet<QString> groups; for(const QString &k : all) groups.insert(k.section('.', 0, 0));
        QStringList g(groups.begin(), groups.end()); g.sort();
        return QString("unknown settings group in key '%1'. Valid groups: %2").arg(key, g.join(", "));
    }
    return QString("unknown settings key '%1'. Valid keys in group '%2':\n  %3").arg(key, group, inGroup.join("\n  "));
}

static bool resolveChannelByName(const QString &name, int &id, QString &err){
    if(name.compare("Current Channel", Qt::CaseInsensitive) == 0 || name.compare("Current", Qt::CaseInsensitive) == 0){ id = 0x0fa2; return true; }
    id = -1;
    for(Channel *c : Memory::channels){
        if(c->rx_frequency == 0 || c->name != name) continue;
        if(id >= 0){ err = QString("channel name '%1' is ambiguous (used by #%2 and #%3); give the numeric channel number").arg(name).arg(id).arg(c->id); return false; }
        id = c->id;
    }
    if(id < 0){ err = QString("no channel named '%1'").arg(name); return false; }
    return true;
}

bool applyJson(const QString &path, QString &err, QStringList &diff){
    QFile f(path);
    if(!f.open(QIODevice::ReadOnly)){ err = "cannot open " + path; return false; }
    QJsonParseError pe;
    const QJsonDocument doc = QJsonDocument::fromJson(f.readAll(), &pe);
    if(doc.isNull() || !doc.isObject()){ err = QString("%1: not a JSON object (%2)").arg(path, pe.errorString()); return false; }
    const QJsonObject obj = doc.object();

    const QVector<Field> reg = registry();
    QMap<QString, Field> byKey;
    for(const Field &fl : reg) byKey.insert(fl.key, fl);

    // Zones before the startup channel inside them, so a channel name resolves against the zone set in the same file.
    QStringList keys = obj.keys();
    std::stable_sort(keys.begin(), keys.end(), [](const QString &a, const QString &b){ return isStartupChannel(a) < isStartupChannel(b); });

    for(const QString &rawKey : keys){
        const QString key = aliases().value(rawKey, rawKey);
        const auto it = byKey.find(key);
        if(it == byKey.end()){ err = unknownKeyError(rawKey); return false; }
        const Field fld = it.value();
        const QJsonValue val = obj.value(rawKey);
        const QString before = describe(fld);
        auto fail = [&](const QString &why){ err = QString("%1: %2").arg(rawKey, why); return false; };

        if(fld.kind == Kind::STR || fld.kind == Kind::BYTES14){
            if(!val.isString()) return fail("expected a string");
            const QString s = val.toString();
            if(fld.kind == Kind::STR) *static_cast<QString *>(fld.ptr) = s;
            else {
                if(s.toLatin1().size() > 14 || s.toLatin1() != s.toUtf8()) return fail("must be at most 14 ASCII characters");
                *static_cast<QByteArray *>(fld.ptr) = s.toLatin1().leftJustified(14, '\0', true);
            }
        } else if(fld.kind == Kind::DBL){
            if(!val.isDouble()) return fail("expected a number");
            *static_cast<double *>(fld.ptr) = val.toDouble();
        } else {
            qint64 x = 0;
            if(val.isBool()) x = val.toBool();
            else if(val.isDouble()){
                const double d = val.toDouble();
                if(d != qint64(d)) return fail("expected a whole number");
                x = qint64(d);
            } else if(val.isString()){
                const QString s = val.toString();
                QString e;
                if(key == "optional.roaming_zone"){
                    int found = -1;
                    for(RoamingZone *rz : Memory::roaming_zones) if(rz->channels.size() > 0 && rz->name == s){ found = rz->id; break; }
                    if(found < 0) return fail(QString("no roaming zone named '%1'").arg(s));
                    x = found;
                } else if(isZoneKey(key)){
                    int found = -1;
                    for(int i = 0; i < Memory::zones.size(); i++) if(Memory::zones[i]->name == s){ found = i; break; }
                    if(found < 0) return fail(QString("no zone named '%1'").arg(s));
                    x = found;
                } else if(isStartupChannel(key)){
                    const int zi = key.endsWith('a') ? Memory::optional_settings->startup_zone_a : Memory::optional_settings->startup_zone_b;
                    const Zone *z = zi < Memory::zones.size() ? Memory::zones[zi] : nullptr;
                    int found = -1;
                    if(z) for(int i = 0; i < z->channels.size(); i++) if(z->channels[i]->name == s){ found = i; break; }
                    if(found < 0) return fail(QString("channel '%1' is not a member of the startup zone").arg(s));
                    x = found;
                } else if(key.startsWith("aprs.digital_report_channel_")){
                    int id; if(!resolveChannelByName(s, id, e)) return fail(e);
                    x = id;
                } else if(isDigitalReport(key, "call_type")){
                    const int i = Constants::CALL_TYPE.indexOf(QRegularExpression("^" + QRegularExpression::escape(s) + "$", QRegularExpression::CaseInsensitiveOption));
                    if(i < 0) return fail(QString("unknown call type '%1'; valid: %2").arg(s, Constants::CALL_TYPE.join(", ")));
                    x = i;
                } else if(enumNames().contains(key)){
                    const QStringList &names = *enumNames().value(key);
                    const int i = names.indexOf(QRegularExpression("^" + QRegularExpression::escape(s) + "$", QRegularExpression::CaseInsensitiveOption));
                    if(i < 0) return fail(QString("unknown value '%1'; valid: %2").arg(s, names.join(", ")));
                    x = i;
                } else if(s.compare("on", Qt::CaseInsensitive) == 0 || s.compare("off", Qt::CaseInsensitive) == 0){
                    x = s.compare("on", Qt::CaseInsensitive) == 0;
                } else return fail(QString("'%1' is not a number and this field has no named values").arg(s));
            } else return fail("expected a number, boolean or string");

            if(isDigitalReport(key, "slot")){
                if(!val.isDouble() || x < 0 || x > 2) return fail("slot must be 0 (channel slot), 1 or 2");
            }
            if(isDigitalReport(key, "tg") && x > 16777215) return fail("DMR id must be at most 16777215");
            qint64 lo, hi;
            if(rangeOf(fld.kind, lo, hi) && (x < lo || x > hi)) return fail(QString("%1 is outside %2..%3").arg(x).arg(lo).arg(hi));
            setRaw(fld, x);
        }
        diff << QString("%1: %2 -> %3").arg(key, before, describe(fld));
    }
    return true;
}
}
