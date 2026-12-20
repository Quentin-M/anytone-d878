#include "build_inputs.h"
#include <QDebug>
#include <QFile>
#include <QRegularExpression>
#include <QSet>
#include "constants.h"
#include "csv.h"
#include "memory/anytone_memory.h"
#include "memory/channel.h"
#include "memory/digital_contact.h"
#include "memory/fm.h"
#include "memory/receive_group_call_list.h"
#include "memory/radioid.h"
#include "memory/roaming_zone.h"
#include "memory/optional_settings.h"
#include "memory/scanlist.h"
#include "memory/talkgroup.h"
#include "memory/hotkey.h"
#include "memory/prefabricated_sms.h"
#include "memory/zone.h"

using namespace Anytone;

namespace BuildInputs {
static QString unquote(QString v){ v = v.trimmed(); if(v.size() >= 2 && v.front() == '"' && v.back() == '"') v = v.mid(1, v.size() - 2); return v; }
static Channel *findChannel(const QString &name, const QString &rx, const QString &tx){
    for(Channel *c : Memory::channels)
        if(c->rx_frequency > 0 && c->name == name && c->getRxFrequencyString() == rx && c->getTxFrequencyString() == tx) return c;
    return nullptr;
}
static int listIndex(const QStringList &list, const QString &v){
    return list.indexOf(QRegularExpression("^" + QRegularExpression::escape(v.trimmed()) + "$", QRegularExpression::CaseInsensitiveOption));
}

bool importScanLists(const QString &path){
    QFile f(path);
    if(!f.open(QIODevice::ReadOnly)){ qCritical() << "cannot open" << path; return false; }
    const QStringList lines = QString::fromUtf8(f.readAll()).split('\n', Qt::SkipEmptyParts);
    if(lines.isEmpty()){ qCritical() << path << ": empty"; return false; }
    QHash<QString, int> col;
    {
        QStringList h = lines[0].trimmed().split(',');
        for(int i = 0; i < h.size(); i++){ QString n = unquote(h[i]); if(i == 0 && n.startsWith(QChar(0xFEFF))) n.remove(0, 1); col.insert(n, i); }
    }
    for(const char *req : {"Scan List Name", "Member", "Member RX Frequency", "Member TX Frequency"})
        if(!col.contains(req)){ qCritical().noquote() << path << ": missing column" << req; return false; }

    ScanList *tmpl = nullptr;
    for(ScanList *sl : Memory::scanlists) if(sl->channels.size() > 0){ tmpl = sl; break; }
    for(ScanList *sl : Memory::scanlists){ sl->channels.clear(); sl->channel_member_idxs.clear(); sl->name.clear(); }
    int slot = 0; bool ok = true;
    for(int i = 1; i < lines.size(); i++){
        const QStringList c = lines[i].trimmed().split(',');
        if(c.size() < col.size()) continue;
        auto cell = [&](const char *name){ return col.contains(name) ? unquote(c.value(col[name])) : QString(); };
        if(slot >= Memory::scanlists.size()){ qCritical() << "too many scan lists"; return false; }
        ScanList *sl = Memory::scanlists.at(slot++);
        if(tmpl){ // keep timing defaults of an existing list
            sl->scan_mode = tmpl->scan_mode; sl->lookback_time_a = tmpl->lookback_time_a; sl->lookback_time_b = tmpl->lookback_time_b;
            sl->dropout_delay_time = tmpl->dropout_delay_time; sl->dwell_time = tmpl->dwell_time;
        }
        sl->priority_channel_select = 0; sl->priority_channel_1 = 0xffff; sl->priority_channel_2 = 0xffff; sl->revert_channel = 0;
        sl->name = cell("Scan List Name");
        const QStringList n = cell("Member").split('|'), rx = cell("Member RX Frequency").split('|'), tx = cell("Member TX Frequency").split('|');
        for(int k = 0; k < n.size() && k < rx.size() && k < tx.size(); k++){
            Channel *ch = findChannel(n[k], rx[k], tx[k]);
            if(!ch){ qCritical().noquote() << "scan list" << sl->name << ": no channel" << n[k] << rx[k] << tx[k]; ok = false; continue; }
            sl->channels.push_back(ch);
            sl->channel_member_idxs.push_back(ch->id);
        }
        // priority channels: stored as 0xffff = Off, 0 = Selected, else 1-based position in the member list
        bool anyPriority = false; int used[2] = {0, 0};
        for(int p = 0; p < 2; p++){
            const QString v = cell(p == 0 ? "Priority Channel 1" : "Priority Channel 2");
            uint16_t &dst = p == 0 ? sl->priority_channel_1 : sl->priority_channel_2;
            if(v.isEmpty() || v.compare("Off", Qt::CaseInsensitive) == 0) continue;
            anyPriority = true; used[p] = 1;
            if(v.compare("Selected", Qt::CaseInsensitive) == 0){ dst = 0; continue; }
            int pos = -1;
            for(int k = 0; k < sl->channels.size(); k++) if(sl->channels[k]->name == v){ pos = k; break; }
            if(pos < 0){ qCritical().noquote() << "scan list" << sl->name << ": priority channel" << v << "is not a member"; ok = false; continue; }
            dst = pos + 1;
        }
        if(anyPriority) sl->priority_channel_select = used[0] + 2 * used[1];
        auto timeCell = [&](const char *column, const QStringList &values, uint8_t &dst){
            const QString v = cell(column); if(v.isEmpty()) return;
            const int idx = listIndex(values, QString::number(v.toDouble(), 'f', 1));
            if(idx < 0){ qCritical().noquote() << "scan list" << sl->name << ":" << column << "must be one of" << values.join(" "); ok = false; return; }
            dst = idx;
        };
        timeCell("Dwell Time", Constants::SCAN_LIST_DROPOUT_DELAY_DWELL_TIME, sl->dwell_time);
        timeCell("Dropout Delay", Constants::SCAN_LIST_DROPOUT_DELAY_DWELL_TIME, sl->dropout_delay_time);
        timeCell("Look Back Time A", Constants::SCAN_LIST_LOOK_BACK_TIME, sl->lookback_time_a);
        timeCell("Look Back Time B", Constants::SCAN_LIST_LOOK_BACK_TIME, sl->lookback_time_b);
        const QString rev = cell("Revert Channel");
        if(!rev.isEmpty()){
            const int idx = listIndex(Constants::SCAN_LIST_REVERT_CHANNEL, rev);
            if(idx < 0){ qCritical().noquote() << "scan list" << sl->name << ": Revert Channel must be one of" << Constants::SCAN_LIST_REVERT_CHANNEL.join(", "); ok = false; }
            else sl->revert_channel = idx;
        }
    }
    return ok;
}

ListNames captureListNames(){
    ListNames n;
    for(Channel *c : Memory::channels){
        if(c->rx_frequency == 0) continue;
        if(c->radio_id_idx < Memory::radioids.size()) n.radioId.insert(c->id, Memory::radioids[c->radio_id_idx]->name);
        if(c->receive_group_call_list_idx < Memory::receive_group_call_lists.size()) n.rxGroup.insert(c->id, Memory::receive_group_call_lists[c->receive_group_call_list_idx]->name);
    }
    const uint8_t rz = Memory::optional_settings->roaming_zone;
    if(rz < Memory::roaming_zones.size()) n.roamingZone = Memory::roaming_zones[rz]->name;
    return n;
}

bool restoreListNames(const ListNames &before, bool radioIdsReplaced, bool rxGroupsReplaced, bool roamingZonesReplaced, bool roamingZoneSetByFile){
    bool ok = true;
    for(Channel *c : Memory::channels){
        if(c->rx_frequency == 0) continue;
        const bool digital = c->channel_type != 0;
        if(radioIdsReplaced && c->temp_radio_id_name.isEmpty()){
            const QString old = before.radioId.value(c->id);
            int found = -1;
            if(!old.isEmpty()) for(RadioId *r : Memory::radioids) if(r->dmr_id && r->name == old){ found = r->id; break; }
            if(found >= 0){ c->radio_id_idx = found; c->radioid = Memory::radioids[found]; }
            else if(digital){ qCritical().noquote() << "channel" << c->name << ": radio id" << old << "is not in --radio-ids"; ok = false; }
            else c->radio_id_idx = 0;
        }
        if(rxGroupsReplaced && c->temp_receive_group_name.isEmpty()){
            const QString old = before.rxGroup.value(c->id);
            int found = -1;
            if(!old.isEmpty()) for(ReceiveGroup *g : Memory::receive_group_call_lists) if(!g->name.isEmpty() && g->name == old){ found = g->id; break; }
            if(found >= 0){ c->receive_group_call_list_idx = found; c->receive_group_list = Memory::receive_group_call_lists[found]; }
            else { if(c->receive_group_call_list_idx != 0xff && !old.isEmpty()) qWarning().noquote() << "channel" << c->name << ": receive group" << old << "is not in --rxgroups, set to None"; c->receive_group_call_list_idx = 0xff; c->receive_group_list = nullptr; }
        }
    }
    if(roamingZonesReplaced && !roamingZoneSetByFile){
        int found = -1;
        for(RoamingZone *z : Memory::roaming_zones) if(!before.roamingZone.isEmpty() && z->name == before.roamingZone){ found = z->id; break; }
        if(found >= 0) Memory::optional_settings->roaming_zone = found;
        else if(Memory::optional_settings->auto_roaming){ qCritical().noquote() << "auto roaming uses roaming zone" << before.roamingZone << "which is not in --roaming-zones; set optional.roaming_zone in --settings"; ok = false; }
        else Memory::optional_settings->roaming_zone = 0;
    }
    return ok;
}

bool resolveChannelLinks(){
    bool ok = true;
    for(Channel *ch : Memory::channels){
        if(ch->rx_frequency == 0) continue;
        const QString sn = ch->temp_scan_list_name.trimmed();
        if(sn.isEmpty() || sn == "Off" || sn == "None"){ ch->scan_list_idx = 0xff; ch->scanlist = nullptr; }
        else {
            ScanList *f = nullptr;
            for(ScanList *sl : Memory::scanlists) if(sl->name == sn){ f = sl; break; }
            if(!f){ qCritical().noquote() << "channel" << ch->name << ": unknown scan list" << sn; ok = false; }
            else { ch->scan_list_idx = f->id; ch->scanlist = f; }
        }
        const QString rn = ch->temp_receive_group_name.trimmed();
        if(rn.isEmpty() || rn == "None" || rn == "Off"){ ch->receive_group_call_list_idx = 0xff; ch->receive_group_list = nullptr; }
        else {
            ReceiveGroup *f = nullptr;
            for(ReceiveGroup *rg : Memory::receive_group_call_lists) if(rg->name == rn){ f = rg; break; }
            if(!f){ qCritical().noquote() << "channel" << ch->name << ": unknown receive group" << rn; ok = false; }
            else { ch->receive_group_call_list_idx = f->id; ch->receive_group_list = f; }
        }
        if(!ch->temp_radio_id_name.isEmpty() && (!ch->radioid || ch->radioid->name != ch->temp_radio_id_name)){
            qCritical().noquote() << "channel" << ch->name << ": unknown radio id" << ch->temp_radio_id_name; ok = false;
        }
        if(!ch->temp_contact_name.isEmpty()){
            Talkgroup *f = nullptr; bool dup = false;
            for(Talkgroup *tg : Memory::talkgroups) if(tg->dmr_id != 0 && tg->name == ch->temp_contact_name){ if(f) dup = true; else f = tg; }
            if(!f || dup){ qCritical().noquote() << "channel" << ch->name << ":" << (dup ? "ambiguous" : "unknown") << "contact" << ch->temp_contact_name; ok = false; }
            else { ch->contact = f; ch->contact_idx = f->id; }
        } else if(ch->temp_contact_tg != 0 && (!ch->contact || ch->contact->dmr_id != uint32_t(ch->temp_contact_tg))){
            qCritical().noquote() << "channel" << ch->name << ": no talkgroup with DMR id" << ch->temp_contact_tg; ok = false;
        }
    }
    return ok;
}

bool checkZoneSelections(){
    bool ok = true;
    auto check = [&](const Zone *z, const char *which, const QVector<QString> &want, uint16_t idx){
        if(want.size() != 3 || want[0].isEmpty()) return;
        Channel *c = idx < z->channels.size() ? z->channels[idx] : nullptr;
        if(!c || c->name != want[0] || c->getRxFrequencyString() != want[1] || c->getTxFrequencyString() != want[2]){
            qCritical().noquote() << "zone" << z->name << ":" << which << "channel" << want[0] << "is not a member of the zone"; ok = false;
        }
    };
    for(const Zone *z : Memory::zones){
        if(z->name.isEmpty()) continue;
        check(z, "A", z->temp_a_channel_name, z->a_channel_idx);
        check(z, "B", z->temp_b_channel_name, z->b_channel_idx);
    }
    return ok;
}

bool importContacts(const QString &path){
    for(DigitalContact *c : Memory::digital_contacts){ c->radio_id = 0; c->callsign.clear(); c->name.clear(); c->city.clear(); c->state.clear(); c->country.clear(); c->remarks.clear(); c->call_type = 0; c->call_alert = 0; }
    CsvList csv(QMap<CsvList::ListType, QString>{{CsvList::DigitalContactList, path}});
    return csv.load();
}

bool importFmBroadcast(const QString &path){
    constexpr int kMaxFm = 100;
    constexpr double kLoMHz = 87.5, kHiMHz = 108.0;
    QFile f(path);
    if(!f.open(QIODevice::ReadOnly)){ qCritical() << "cannot open" << path; return false; }
    const QStringList lines = QString::fromUtf8(f.readAll()).split('\n', Qt::SkipEmptyParts);
    if(lines.isEmpty()){ qCritical() << path << ": empty"; return false; }
    QHash<QString, int> col;
    {
        QStringList h = lines[0].trimmed().split(',');
        for(int i = 0; i < h.size(); i++){ QString n = unquote(h[i]); if(i == 0 && n.startsWith(QChar(0xFEFF))) n.remove(0, 1); col.insert(n, i); }
    }
    if(!col.contains("Frequency")){ qCritical().noquote() << path << ": missing column Frequency"; return false; }
    if(lines.size() - 1 > kMaxFm){ qCritical().noquote() << path << QString(": %1 rows, the radio holds %2 FM broadcast channels").arg(lines.size() - 1).arg(kMaxFm); return false; }
    QList<std::pair<int, QString>> rows;
    QSet<int> seen;
    for(int i = 1; i < lines.size(); i++){
        const QStringList c = lines[i].trimmed().split(',');
        bool ok = false;
        const double mhz = unquote(c.value(col["Frequency"])).toDouble(&ok);
        if(!ok || mhz < kLoMHz || mhz > kHiMHz){ qCritical().noquote() << path << QString(": row %1: frequency must be %2-%3 MHz").arg(i).arg(kLoMHz).arg(kHiMHz); return false; }
        const int units = qRound(mhz * 10000);   // 100 Hz units, as the radio stores them
        if(seen.contains(units)){ qCritical().noquote() << path << QString(": row %1: duplicate frequency %2").arg(i).arg(mhz); return false; }
        seen.insert(units);
        rows.append({units, col.contains("Name") ? unquote(c.value(col["Name"])) : QString()});
    }
    for(int i = 0; i < kMaxFm; i++){ FM *fm = Memory::fm_channels.at(i); fm->frequency = 0; fm->name.clear(); fm->scan_add = true; }
    for(int i = 0; i < rows.size(); i++){ Memory::fm_channels.at(i)->frequency = rows[i].first; Memory::fm_channels.at(i)->name = rows[i].second; }
    return true;
}

bool importHotkeys(const QString &path){
    QFile f(path);
    if(!f.open(QIODevice::ReadOnly)){ qCritical() << "cannot open" << path; return false; }
    const QStringList lines = QString::fromUtf8(f.readAll()).split('\n', Qt::SkipEmptyParts);
    if(lines.isEmpty()){ qCritical() << path << ": empty"; return false; }
    QHash<QString, int> col;
    {
        const QStringList h = lines[0].trimmed().split(',');
        for(int i = 0; i < h.size(); i++){ QString n = unquote(h[i]); if(i == 0 && n.startsWith(QChar(0xFEFF))) n.remove(0, 1); col.insert(n, i); }
    }
    for(const char *need : {"Key", "Call", "Contact"})
        if(!col.contains(need)){ qCritical().noquote() << path << ": missing column" << need; return false; }
    // firmware digital call type; Call Tip is the DMR call alert: the other radio rings until answered
    static const QHash<QString, int> kCalls = {{"Group Call", 0}, {"Private Call", 1}, {"All Call", 2}, {"Call Tip", 4}};
    QSet<QString> seen;
    for(int i = 1; i < lines.size(); i++){
        const QStringList c = lines[i].trimmed().split(',');
        const QString key = unquote(c.value(col["Key"])), call = unquote(c.value(col["Call"])), contact = unquote(c.value(col["Contact"]));
        HotkeyKey *hk = nullptr;
        for(HotkeyKey *k : Memory::hotkey->key_list) if(k->name == key){ hk = k; break; }
        if(!hk){ qCritical().noquote() << path << QString(": row %1: unknown key \"%2\"").arg(i).arg(key); return false; }
        if(seen.contains(key)){ qCritical().noquote() << path << QString(": row %1: duplicate key \"%2\"").arg(i).arg(key); return false; }
        seen.insert(key);
        const int ct = kCalls.value(call, -1);
        if(ct < 0){ qCritical().noquote() << path << QString(": row %1: call must be one of Group Call, Private Call, All Call, Call Tip").arg(i); return false; }
        Talkgroup *found = nullptr; bool dup = false;
        for(Talkgroup *tg : Memory::talkgroups) if(tg->dmr_id != 0 && tg->name == contact){ if(found) dup = true; else found = tg; }
        if(!found || dup){ qCritical().noquote() << path << QString(": row %1: %2 contact \"%3\"").arg(i).arg(dup ? "ambiguous" : "unknown", contact); return false; }
        hk->mode = 0; hk->menu = 0; hk->call_type = 1; hk->digi_call_type = uint8_t(ct); hk->call_obj = uint32_t(found->id); hk->content = 0xff;
        hk->talkgroup = found;
    }
    return true;
}

bool importSms(const QString &path){
    constexpr int kMax = 100, kMaxChars = 99;
    QFile f(path);
    if(!f.open(QIODevice::ReadOnly)){ qCritical() << "cannot open" << path; return false; }
    QStringList texts;
    for(const QString &raw : QString::fromUtf8(f.readAll()).split('\n')){
        const QString t = raw.trimmed();
        if(t.isEmpty()) continue;
        if(t.size() > kMaxChars){ qCritical().noquote() << path << QString(": message %1 has %2 characters, the radio holds %3").arg(texts.size() + 1).arg(t.size()).arg(kMaxChars); return false; }
        for(const QChar ch : t) if(ch.unicode() < 0x20 || ch.unicode() > 0x7e){ qCritical().noquote() << path << QString(": message %1: only printable ASCII").arg(texts.size() + 1); return false; }
        texts << t;
    }
    if(texts.size() > kMax){ qCritical().noquote() << path << QString(": %1 messages, the radio holds %2").arg(texts.size()).arg(kMax); return false; }
    for(PrefabricatedSms *s : Memory::prefabricated_sms_list) s->text.clear();
    for(int i = 0; i < texts.size(); i++) Memory::prefabricated_sms_list.at(i)->text = texts[i];
    return true;
}
}
