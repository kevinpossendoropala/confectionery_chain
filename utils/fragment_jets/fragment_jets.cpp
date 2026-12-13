// fragment_jets: hadronize the BBMG-quenched hard partons with PYTHIA8.
//
//   fragment_jets <config_file> [--dry-run]
//
// Inputs
//   dijets_csv   sample_dijets CSV: flavour (pid), mass and kinematics (pT, phi, y)
//                of every hard parton, one row per parton.
//   jet_final    CCAKE jet_final.dat: the same partons in the same order, with the
//                energy left after BBMG energy loss and where/when each one stopped.
// Output
//   hadrons_file one row per final hadron per fragmentation sample:
//                sample dijet_id parton_idx pdg E px py pz m t x y z system_type from_remnant
//
// Physics
//   BBMG keeps each parton's direction and only drains its energy, so the quenched
//   parton is the original one with energy E' = E - dE along the same direction
//   (mass shell kept for c/b quarks). The partons are fragmented with the Lund string:
//   * a dijet whose two prongs both survive and form a colour singlet (g g, or a
//     quark with an antiquark) becomes ONE string (system_type 0);
//   * any other surviving prong is closed with soft "remnant" partons of energy
//     remnant_energy along the beam axis (system_type 1): a quark gets an antiquark,
//     an antiquark a quark, a gluon a quark-antiquark pair. In the rest frame of the
//     string, hadrons moving backward relative to the prong come from the remnant
//     end and are flagged from_remnant = 1.
//   Each hadron is placed where CCAKE stopped its parton (t = tau cosh(eta_s),
//   z = tau sinh(eta_s)) plus its Lund space-time production vertex from PYTHIA
//   (Fragmentation:setVertices): the string starts hadronizing where the parton
//   left the medium. There is no parton shower; see README.md.

#include <algorithm>
#include <cmath>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <map>
#include <random>
#include <set>
#include <sstream>
#include <string>
#include <unordered_map>
#include <vector>
#include "Pythia8/Pythia.h"

using namespace std;
using namespace Pythia8;

namespace {

[[noreturn]] void die(const string& msg) {
    cerr << "Error: " << msg << "\n";
    exit(1);
}

// ─── Config: INI → "section.key" → value (same format as sample_dijets) ──────

void trim(string& s) {
    size_t a = s.find_first_not_of(" \t\r\n");
    size_t b = s.find_last_not_of(" \t\r\n");
    s = (a == string::npos) ? "" : s.substr(a, b - a + 1);
}

unordered_map<string, string> read_config(const string& path) {
    ifstream file(path);
    if (!file) die("cannot open " + path);
    unordered_map<string, string> cfg;
    string line, section;
    while (getline(file, line)) {
        trim(line);
        if (line.empty() || line[0] == '#' || line[0] == ';') continue;
        if (line[0] == '[') { section = line.substr(1, line.find(']') - 1); continue; }
        size_t eq = line.find('=');
        if (eq == string::npos) continue;
        string key = line.substr(0, eq), val = line.substr(eq + 1);
        trim(key); trim(val);
        cfg[section + "." + key] = val;
    }
    return cfg;
}

string cfg_get(const unordered_map<string, string>& cfg, const string& key) {
    auto it = cfg.find(key);
    if (it == cfg.end()) die("missing config key: " + key);
    return it->second;
}

string cfg_get_or(const unordered_map<string, string>& cfg, const string& key,
                  const string& fallback) {
    auto it = cfg.find(key);
    return (it == cfg.end() || it->second.empty()) ? fallback : it->second;
}

vector<string> split_csv(const string& line) {
    vector<string> fields;
    stringstream ss(line);
    string field;
    while (getline(ss, field, ',')) { trim(field); fields.push_back(field); }
    return fields;
}

vector<string> whitespace_tokens(const string& line) {
    istringstream iss(line);
    vector<string> tokens;
    string token;
    while (iss >> token) tokens.push_back(token);
    return tokens;
}

// ─── Inputs ──────────────────────────────────────────────────────────────────

struct HardParton {            // one sample_dijets CSV row
    int dijet_id, parton_idx, pid;
    double mass, pT, phi, y;
};

// Header-driven, so both the C++ and the Python sampler schemas work.
vector<HardParton> read_dijets_csv(const string& path) {
    ifstream file(path);
    if (!file) die("cannot open " + path);
    string line;
    if (!getline(file, line)) die(path + " is empty");
    const vector<string> names = split_csv(line);
    auto column = [&](const string& name) {
        auto it = find(names.begin(), names.end(), name);
        if (it == names.end()) die(path + ": missing column '" + name + "'");
        return static_cast<size_t>(it - names.begin());
    };
    const size_t c_dijet = column("dijet_id"), c_idx = column("parton_idx"),
                 c_pid = column("pid"), c_mass = column("mass"), c_pT = column("pT"),
                 c_phi = column("phi"), c_y = column("y");
    vector<HardParton> partons;
    while (getline(file, line)) {
        trim(line);
        if (line.empty()) continue;
        const vector<string> f = split_csv(line);
        if (f.size() < names.size()) die(path + ": short row: " + line);
        partons.push_back({stoi(f[c_dijet]), stoi(f[c_idx]),
                           static_cast<int>(lround(stod(f[c_pid]))),
                           stod(f[c_mass]), stod(f[c_pT]), stod(f[c_phi]), stod(f[c_y])});
    }
    return partons;
}

struct CcakeFinal {            // one CCAKE jet_final.dat row
    int id, pdg;
    double E0, E_final, x0, y0, eta0, x, y, eta, tau_final, tau_stop, phi, rapidity, T_final;
    int status;                // 0 active at end, 1 exited, 2 absorbed
};

// Tokens are converted with stod so a "nan" temperature does not abort the read.
vector<CcakeFinal> read_jet_final(const string& path) {
    ifstream file(path);
    if (!file) die("cannot open " + path);
    vector<CcakeFinal> rows;
    string line;
    while (getline(file, line)) {
        if (line.empty() || line[0] == '#') continue;
        const vector<string> t = whitespace_tokens(line);
        if (t.empty()) continue;
        if (t.size() != 16) die(path + ": expected 16 columns, got " + to_string(t.size()) + ": " + line);
        CcakeFinal r;
        r.id = stoi(t[0]);        r.pdg = stoi(t[1]);
        r.E0 = stod(t[2]);        r.E_final = stod(t[3]);
        r.x0 = stod(t[4]);        r.y0 = stod(t[5]);        r.eta0 = stod(t[6]);
        r.x = stod(t[7]);         r.y = stod(t[8]);         r.eta = stod(t[9]);
        r.tau_final = stod(t[10]); r.tau_stop = stod(t[11]);
        r.phi = stod(t[12]);      r.rapidity = stod(t[13]); r.T_final = stod(t[14]);
        r.status = stoi(t[15]);
        rows.push_back(r);
    }
    return rows;
}

set<int> load_smash_pdg_list(const string& path) {
    ifstream file(path);
    if (!file) die("cannot open stable_list " + path);
    set<int> codes;
    string line;
    while (getline(file, line)) {
        const vector<string> t = whitespace_tokens(line.substr(0, line.find('#')));
        for (size_t i = 4; i < t.size(); ++i) {   // name mass width parity pdg [pdg ...]
            try { codes.insert(abs(stoi(t[i]))); } catch (...) {}
        }
    }
    return codes;
}

// ─── Quenched partons ────────────────────────────────────────────────────────

struct Prong {
    int row, dijet_id, parton_idx, pid;
    double mass, y, phi;
    double E_initial;          // energy of the hard parton, mT cosh(y)
    double E_lost;             // BBMG energy loss, E0 - E_final from CCAKE
    double E_quenched;         // E_initial - E_lost
    Vec4 p;                    // quenched four-momentum (valid when alive)
    double t, x, yv, z;        // where the parton stopped (Cartesian, fm)
    bool alive;
    string fate;               // exited / active / absorbed / stopped
};

vector<Prong> join_inputs(const vector<HardParton>& hard, const vector<CcakeFinal>& fin) {
    if (hard.size() != fin.size())
        die("the dijets CSV lists " + to_string(hard.size()) + " partons but jet_final.dat lists "
            + to_string(fin.size()) + " (CCAKE must run with hydro.jets.auto_partner: false)");
    const double tol = 1e-5;
    vector<Prong> prongs;
    for (size_t i = 0; i < hard.size(); ++i) {
        const HardParton& h = hard[i];
        const CcakeFinal& f = fin[i];
        auto mismatch = [&](const string& what) {
            die("parton " + to_string(i) + ": " + what + " differs between the dijets CSV and "
                "jet_final.dat; are they from the same event?");
        };
        if (f.id != static_cast<int>(i)) mismatch("row id");
        if (f.pdg != 0 && f.pdg != h.pid) mismatch("PDG id");
        if (fabs(remainder(f.phi - h.phi, 2.0 * M_PI)) > tol) mismatch("phi");
        if (f.rapidity != 0.0 && fabs(f.rapidity - h.y) > tol) mismatch("rapidity"); // 0 in 2D runs
        if (fabs(f.E0 - h.pT * cosh(f.rapidity)) > tol * max(1.0, f.E0)) mismatch("initial energy");

        Prong p;
        p.row = static_cast<int>(i);
        p.dijet_id = h.dijet_id; p.parton_idx = h.parton_idx; p.pid = h.pid;
        p.mass = h.mass; p.y = h.y; p.phi = h.phi;
        const double mT = sqrt(h.pT * h.pT + h.mass * h.mass);
        const double px = h.pT * cos(h.phi), py = h.pT * sin(h.phi), pz = mT * sinh(h.y);
        p.E_initial  = mT * cosh(h.y);
        p.E_lost     = f.E0 - f.E_final;
        p.E_quenched = p.E_initial - p.E_lost;
        const double tau = (f.tau_stop > 0.0) ? f.tau_stop : f.tau_final;
        p.t = tau * cosh(f.eta); p.z = tau * sinh(f.eta); p.x = f.x; p.yv = f.y;
        if (!(f.E_final > 0.0)) {
            p.alive = false; p.fate = "absorbed";
        } else if (!(p.E_quenched > h.mass) || !(p.E_quenched > 0.0)) {
            p.alive = false; p.fate = "stopped";   // heavy quark pushed below its mass shell
        } else {
            p.alive = true;
            p.fate = (f.status == 1) ? "exited" : (f.status == 0 ? "active" : "status" + to_string(f.status));
            const double scale = sqrt(p.E_quenched * p.E_quenched - h.mass * h.mass)
                               / sqrt(px * px + py * py + pz * pz);
            p.p = Vec4(scale * px, scale * py, scale * pz, p.E_quenched);
        }
        prongs.push_back(p);
    }
    return prongs;
}

// ─── String systems ──────────────────────────────────────────────────────────

bool is_quark(int id) { return id != 0 && abs(id) <= 6; }

bool forms_singlet(int a, int b) {
    if (a == 21 && b == 21) return true;
    return is_quark(a) && is_quark(b) && ((a > 0) != (b > 0));
}

struct JetSystem {
    int type;                  // 0 = dijet string, 1 = prong closed by remnant(s)
    vector<int> prongs;        // indices into the prong list
};

vector<JetSystem> make_systems(const vector<Prong>& prongs) {
    map<int, vector<int>> by_dijet;
    for (size_t i = 0; i < prongs.size(); ++i) by_dijet[prongs[i].dijet_id].push_back(static_cast<int>(i));
    vector<JetSystem> systems;
    for (const auto& entry : by_dijet) {
        vector<int> alive;
        for (int i : entry.second) {
            if (!prongs[i].alive) continue;
            if (prongs[i].pid != 21 && !is_quark(prongs[i].pid)) {
                cerr << "[warn] parton " << i << " has non-parton pid " << prongs[i].pid << ", skipped\n";
                continue;
            }
            alive.push_back(i);
        }
        if (alive.size() == 2 && forms_singlet(prongs[alive[0]].pid, prongs[alive[1]].pid)) {
            systems.push_back({0, alive});
        } else {
            for (int i : alive) systems.push_back({1, {i}});
        }
    }
    return systems;
}

struct RecordEntry { int system; int prong; };   // prong = -1 for a remnant

// Fill `event` with every system's partons (status 23, explicit colour tags).
void build_event(Event& event, const ParticleData& pdt, Rndm& rndm,
                 const vector<Prong>& prongs, const vector<JetSystem>& systems,
                 double remnant_energy, double min_string_mass,
                 vector<RecordEntry>& entries) {
    event.reset();                        // entry 0 is PYTHIA's event-system line
    entries.assign(1, {-1, -1});
    auto add = [&](int id, int col, int acol, const Vec4& p, double m, int system, int prong) {
        event.append(id, 23, col, acol, p.px(), p.py(), p.pz(), p.e(), m);
        entries.push_back({system, prong});
    };
    auto remnant_momentum = [&](int id, double direction) {
        const double m = pdt.m0(abs(id));
        const double E = max(remnant_energy, 1.5 * m);
        return Vec4(0.0, 0.0, direction * sqrt(E * E - m * m), E);
    };

    for (int s = 0; s < static_cast<int>(systems.size()); ++s) {
        const JetSystem& sys = systems[s];
        const int c1 = 101 + 10 * s, c2 = c1 + 1;   // distinct tags keep systems apart
        if (sys.type == 0) {
            for (int k = 0; k < 2; ++k) {
                const Prong& a = prongs[sys.prongs[k]];
                if (a.pid == 21)      add(21, k == 0 ? c1 : c2, k == 0 ? c2 : c1, a.p, 0.0, s, sys.prongs[k]);
                else if (a.pid > 0)   add(a.pid, c1, 0, a.p, a.mass, s, sys.prongs[k]);
                else                  add(a.pid, 0, c1, a.p, a.mass, s, sys.prongs[k]);
            }
            continue;
        }
        // Single prong: close it with soft beam remnants. Light quarks get their own
        // antiflavour (no net flavour from the remnant), heavy quarks and gluons u/d.
        const int ip = sys.prongs[0];
        const Prong& a = prongs[ip];
        const int light = (rndm.flat() < 0.5) ? 1 : 2;
        vector<int> remnants;
        if (a.pid == 21) remnants = {light, -light};
        else {
            const int flavour = (abs(a.pid) <= 3) ? abs(a.pid) : light;
            remnants = {a.pid > 0 ? -flavour : flavour};
        }
        // Remnants go along the beam in the prong's longitudinal hemisphere (smaller
        // string mass, fewer remnant hadrons); flip if that string is too light.
        double direction = (a.y >= 0.0) ? 1.0 : -1.0;
        Vec4 total = a.p;
        for (int id : remnants) total += remnant_momentum(id, direction);
        if (total.mCalc() < min_string_mass) direction = -direction;

        if (a.pid == 21) {
            add(21, c1, c2, a.p, 0.0, s, ip);
            add(remnants[0], c2, 0, remnant_momentum(remnants[0], direction), pdt.m0(abs(remnants[0])), s, -1);
            add(remnants[1], 0, c1, remnant_momentum(remnants[1], direction), pdt.m0(abs(remnants[1])), s, -1);
        } else if (a.pid > 0) {
            add(a.pid, c1, 0, a.p, a.mass, s, ip);
            add(remnants[0], 0, c1, remnant_momentum(remnants[0], direction), pdt.m0(abs(remnants[0])), s, -1);
        } else {
            add(a.pid, 0, c1, a.p, a.mass, s, ip);
            add(remnants[0], c1, 0, remnant_momentum(remnants[0], direction), pdt.m0(abs(remnants[0])), s, -1);
        }
    }
}

// ─── Hadron attribution ──────────────────────────────────────────────────────

struct Attribution { int prong; int system; int from_remnant; };

// Walk mother1() up to the input parton that seeded the hadron's string, keeping
// the primary hadron so decay products share their parent's side. In the string
// rest frame the hadron belongs to the prong it moves along; for a remnant-closed
// string a hadron moving backward relative to the prong is from the remnant end.
Attribution attribute(const Event& ev, int i, int n_input, const vector<RecordEntry>& entries,
                      const vector<JetSystem>& systems, const vector<vector<int>>& system_entries,
                      const vector<Vec4>& system_p) {
    int k = i, primary = i;
    for (int guard = 0; k > n_input && guard < 100000; ++guard) {
        if (ev[k].isHadron()) primary = k;
        const int mother = ev[k].mother1();
        if (mother <= 0) break;
        k = mother;
    }
    if (k < 1 || k > n_input) return {-1, -1, 0};
    const int s = entries[k].system;
    Vec4 q = ev[primary].p();
    q.bstback(system_p[s]);
    int best = -1;
    double best_cos = -2.0;
    for (int j : system_entries[s]) {
        if (entries[j].prong < 0) continue;
        Vec4 n = ev[j].p();
        n.bstback(system_p[s]);
        const double c = (q.px() * n.px() + q.py() * n.py() + q.pz() * n.pz())
                       / max(1e-12, q.pAbs() * n.pAbs());
        if (c > best_cos) { best_cos = c; best = entries[j].prong; }
    }
    const int from_remnant = (systems[s].type == 1 && best_cos < 0.0) ? 1 : 0;
    return {best, s, from_remnant};
}

int nearest_prong(const vector<Prong>& prongs, const Particle& h) {
    int best = -1;
    double best_d2 = 1e300;
    for (size_t j = 0; j < prongs.size(); ++j) {
        if (!prongs[j].alive) continue;
        const double dphi = remainder(h.phi() - prongs[j].phi, 2.0 * M_PI);
        const double d2 = pow2(h.y() - prongs[j].y) + dphi * dphi;
        if (d2 < best_d2) { best_d2 = d2; best = static_cast<int>(j); }
    }
    return best;
}

int seed_for(long long base, int sample, int attempt) {
    const long long span = 899999999LL;        // PYTHIA accepts seeds 1..900000000
    return static_cast<int>(1 + (base - 1 + sample + 1000003LL * attempt) % span);
}

}  // namespace

// ─── Main ────────────────────────────────────────────────────────────────────

int main(int argc, char* argv[]) {
    if (argc < 2 || argc > 3 || (argc == 3 && string(argv[2]) != "--dry-run")) {
        cerr << "Usage: " << argv[0] << " <config_file> [--dry-run]\n";
        return 1;
    }
    const bool dry_run = (argc == 3);

    const auto cfg = read_config(argv[1]);
    const string dijets_csv     = cfg_get(cfg, "input.dijets_csv");
    const string jet_final      = cfg_get(cfg, "input.jet_final");
    const string hadrons_file   = cfg_get(cfg, "output.hadrons_file");
    const int    n_samples      = stoi(cfg_get_or(cfg, "output.n_samples", "1"));
    long long    seed           = stoll(cfg_get_or(cfg, "pythia.seed", "0"));
    const double remnant_energy = stod(cfg_get_or(cfg, "pythia.remnant_energy", "1.0"));
    const string stable_list    = cfg_get_or(cfg, "pythia.stable_list", "");
    vector<pair<int, string>> extra;
    for (const auto& kv : cfg)
        if (kv.first.rfind("pythia.extra_", 0) == 0) extra.push_back({stoi(kv.first.substr(13)), kv.second});
    sort(extra.begin(), extra.end());
    if (n_samples < 1) die("n_samples must be >= 1");
    if (!(remnant_energy > 0.0)) die("remnant_energy must be > 0");

    const vector<Prong> prongs = join_inputs(read_dijets_csv(dijets_csv), read_jet_final(jet_final));
    const vector<JetSystem> systems = make_systems(prongs);

    cout << "[info] " << prongs.size() << " parton(s), " << systems.size() << " string system(s)\n";
    cout << fixed << setprecision(3);
    cout << "  row dijet idx   pid   E_initial     E_lost  E_quenched  fate        t[fm]    x[fm]    y[fm]    z[fm]\n";
    for (const Prong& p : prongs)
        cout << setw(5) << p.row << setw(6) << p.dijet_id << setw(4) << p.parton_idx << setw(6) << p.pid
             << setw(12) << p.E_initial << setw(11) << p.E_lost << setw(12) << p.E_quenched << "  "
             << left << setw(9) << p.fate << right << setw(9) << p.t << setw(9) << p.x
             << setw(9) << p.yv << setw(9) << p.z << "\n";
    for (size_t s = 0; s < systems.size(); ++s) {
        cout << "  system " << s << (systems[s].type == 0 ? ": dijet string, prongs" : ": remnant-closed, prong");
        for (int i : systems[s].prongs) cout << " " << i;
        cout << "\n";
    }

    if (seed <= 0) {
        random_device rd;
        seed = 1 + static_cast<long long>(rd() % 899999999u);
        cout << "[info] seed drawn from the hardware RNG: " << seed << "\n";
    }

    ofstream out;
    auto open_output = [&]() {
        out.open(hadrons_file);
        if (!out) die("cannot write " + hadrons_file);
        out << "# fragment_jets: PYTHIA8 string fragmentation of BBMG-quenched partons\n";
        out << "# n_samples = " << n_samples << "\n";
        out << "# seed = " << seed << "\n";
        out << "# system_type: 0 = dijet string, 1 = prong closed by beam remnant(s), 9 = unattributed\n";
        out << "# from_remnant: 1 = hadron moves backward w.r.t. its prong in the string rest frame\n";
        out << "# t x y z [fm]: parton stop point + the hadron's Lund production vertex\n";
        out << "# sample dijet_id parton_idx pdg E px py pz m t x y z system_type from_remnant\n";
        out << fixed << setprecision(10);
    };

    if (systems.empty()) {
        if (!dry_run) open_output();
        cout << "[info] no surviving parton to fragment" << (dry_run ? "" : "; wrote an empty " + hadrons_file) << "\n";
        return 0;
    }

    Pythia pythia;
    pythia.readString("ProcessLevel:all = off");   // the event record is filled by hand
    pythia.readString("Check:event = off");        // hand-built record; conservation checked below
    pythia.readString("Print:quiet = on");
    pythia.readString("Next:numberCount = 0");
    pythia.readString("Next:numberShowInfo = 0");
    pythia.readString("Next:numberShowProcess = 0");
    pythia.readString("Next:numberShowEvent = 0");
    pythia.readString("Random:setSeed = on");
    pythia.readString("Random:seed = " + to_string(seed_for(seed, 0, 0)));
    pythia.readString("Fragmentation:setVertices = on");   // Lund space-time vertices
    if (stable_list.empty()) pythia.readString("HadronLevel:Decay = off");
    for (const auto& kv : extra)
        if (!pythia.readString(kv.second)) die("PYTHIA rejected setting: " + kv.second);
    const double min_string_mass = 2.0 * pythia.settings.parm("HadronLevel:mStringMin");

    vector<RecordEntry> entries;
    if (dry_run) {
        Event event;
        event.init("fragment_jets dry run", &pythia.particleData);
        pythia.rndm.init(seed_for(seed, 0, 0));
        build_event(event, pythia.particleData, pythia.rndm, prongs, systems,
                    remnant_energy, min_string_mass, entries);
        cout << "[dry-run] PYTHIA input record for sample 0:\n";
        cout << "  entry    id   col  acol          px          py          pz           E        m  system prong\n";
        for (int j = 1; j < event.size(); ++j)
            cout << setw(7) << j << setw(6) << event[j].id() << setw(6) << event[j].col() << setw(6)
                 << event[j].acol() << setw(12) << event[j].px() << setw(12) << event[j].py()
                 << setw(12) << event[j].pz() << setw(12) << event[j].e() << setw(9) << event[j].m()
                 << setw(8) << entries[j].system << setw(6) << entries[j].prong << "\n";
        return 0;
    }

    if (!pythia.init()) die("PYTHIA initialization failed");
    if (!stable_list.empty()) {
        int n_stable = 0;
        for (int id : load_smash_pdg_list(stable_list))
            if (pythia.particleData.isParticle(id)) { pythia.particleData.mayDecay(id, false); ++n_stable; }
        cout << "[info] " << n_stable << " species known to SMASH kept stable (SMASH decays them)\n";
    }

    open_output();
    const size_t np = prongs.size();
    vector<double> n_kept(np, 0.0), E_kept(np, 0.0), E_remnant(np, 0.0), dt_kept(np, 0.0);
    int n_failed = 0;
    long long n_rows = 0, n_unattributed = 0;
    double max_violation = 0.0;

    for (int k = 0; k < n_samples; ++k) {
        bool ok = false;
        for (int attempt = 0; attempt < 5 && !ok; ++attempt) {
            pythia.rndm.init(seed_for(seed, k, attempt));
            build_event(pythia.event, pythia.particleData, pythia.rndm, prongs, systems,
                        remnant_energy, min_string_mass, entries);
            ok = pythia.next();
        }
        if (!ok) {
            ++n_failed;
            cerr << "[warn] sample " << k << ": hadronization failed 5 times, no hadrons written\n";
            continue;
        }

        const Event& ev = pythia.event;
        const int n_input = static_cast<int>(entries.size()) - 1;
        vector<vector<int>> system_entries(systems.size());
        vector<Vec4> system_p(systems.size());
        Vec4 p_in, p_out;
        for (int j = 1; j <= n_input; ++j) {
            system_entries[entries[j].system].push_back(j);
            system_p[entries[j].system] += ev[j].p();
            p_in += ev[j].p();
        }
        for (int i = 0; i < ev.size(); ++i) {
            if (!ev[i].isFinal()) continue;
            p_out += ev[i].p();
            Attribution a = attribute(ev, i, n_input, entries, systems, system_entries, system_p);
            int system_type = (a.system >= 0) ? systems[a.system].type : 9;
            if (a.prong < 0) {
                ++n_unattributed;
                a.prong = nearest_prong(prongs, ev[i]);
                system_type = 9;
            }
            const Prong& pr = prongs[a.prong];
            // Formation point: parton stop point + Lund vertex (string breakup, or decay
            // vertex for products of PYTHIA decays; relative to the string origin, mm -> fm),
            // then a 1e-3 fm/c free-streaming step so decay products sharing a vertex get
            // distinct positions (SMASH rejects more than two particles at one point).
            const Vec4 v = ev[i].vProd() * MM2FM;
            const double dt_stream = 1e-3, step = dt_stream / ev[i].e();
            out << k << " " << pr.dijet_id << " " << pr.parton_idx << " " << ev[i].id() << " "
                << ev[i].e() << " " << ev[i].px() << " " << ev[i].py() << " " << ev[i].pz() << " "
                << ev[i].m() << " " << pr.t + v.e() + dt_stream << " "
                << pr.x + v.px() + ev[i].px() * step << " " << pr.yv + v.py() + ev[i].py() * step << " "
                << pr.z + v.pz() + ev[i].pz() * step << " "
                << system_type << " " << a.from_remnant << "\n";
            ++n_rows;
            if (a.from_remnant) E_remnant[a.prong] += ev[i].e();
            else { E_kept[a.prong] += ev[i].e(); n_kept[a.prong] += 1.0; dt_kept[a.prong] += v.e(); }
        }
        const Vec4 d = p_out - p_in;
        max_violation = max({max_violation, fabs(d.px()), fabs(d.py()), fabs(d.pz()), fabs(d.e())});
    }
    out.close();

    const int n_ok = n_samples - n_failed;
    cout << "[info] wrote " << n_rows << " hadrons from " << n_ok << "/" << n_samples
         << " samples to " << hadrons_file << "\n";
    cout << "[info] per-prong means over successful samples (kept = prong side of its string):\n";
    cout << "  row   pid  E_quenched   <n_kept>    <E_kept>  <E_remnant_side>  <t_form-t_stop>[fm]\n";
    for (size_t i = 0; i < np; ++i) {
        if (!prongs[i].alive) continue;
        const double norm = max(1, n_ok);
        cout << setw(5) << i << setw(6) << prongs[i].pid << setw(12) << prongs[i].E_quenched
             << setw(11) << n_kept[i] / norm << setw(12) << E_kept[i] / norm
             << setw(18) << E_remnant[i] / norm << setw(20) << dt_kept[i] / max(1.0, n_kept[i]) << "\n";
    }
    cout << scientific << setprecision(2)
         << "[info] max four-momentum non-conservation in a sample: " << max_violation << " GeV\n";
    if (n_unattributed > 0)
        cerr << "[warn] " << n_unattributed << " hadrons could not be traced to their string; "
             << "assigned to the nearest prong with system_type 9\n";
    if (n_ok == 0) { cerr << "Error: every sample failed to hadronize\n"; return 2; }
    return 0;
}
