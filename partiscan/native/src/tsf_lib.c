/* TinySoundFont built as a shared library for PartiScan (loaded with ctypes, see partiscan/tsf.py).
 *
 * TinySoundFont: Copyright (C) 2017-2023 Bernhard Schelling, MIT license (LICENSE-TinySoundFont.txt).
 * stb_vorbis: Sean Barrett, public domain / MIT (decoding of the Ogg Vorbis samples of .sf3 files).
 *
 * Build: python tools/build_tsf.py (Windows DLL cross-compiled with MinGW-w64, macOS / Linux with cc). */
#if defined(_WIN32)
#define PS_EXPORT __declspec(dllexport)
#else
#define PS_EXPORT __attribute__((visibility("default")))
#endif

#include "stb_vorbis.c"

#define TSF_IMPLEMENTATION
#define TSF_STATIC
#include "tsf.h"

/* exported API: thin wrappers (the TinySoundFont functions stay static) */
PS_EXPORT tsf* ps_load(const char* filename) { return tsf_load_filename(filename); }
PS_EXPORT tsf* ps_load_memory(const void* buffer, int size) { return tsf_load_memory(buffer, size); }
PS_EXPORT void ps_close(tsf* f) { tsf_close(f); }
PS_EXPORT void ps_set_output(tsf* f, int samplerate, float gain_db) {
    tsf_set_output(f, TSF_STEREO_INTERLEAVED, samplerate, gain_db);
}
PS_EXPORT int ps_set_max_voices(tsf* f, int n) { return tsf_set_max_voices(f, n); }
PS_EXPORT const char* ps_preset_name(tsf* f, int bank, int preset) { return tsf_bank_get_presetname(f, bank, preset); }
PS_EXPORT int ps_preset_index(tsf* f, int bank, int preset) { return tsf_get_presetindex(f, bank, preset); }
PS_EXPORT int ps_channel_preset(tsf* f, int channel, int bank, int preset, int drums) {
    if (drums) return tsf_channel_set_presetnumber(f, channel, preset, 1);
    return tsf_channel_set_bank_preset(f, channel, bank, preset);
}
PS_EXPORT int ps_note_on(tsf* f, int channel, int key, float vel) { return tsf_channel_note_on(f, channel, key, vel); }
PS_EXPORT void ps_note_off(tsf* f, int channel, int key) { tsf_channel_note_off(f, channel, key); }
PS_EXPORT int ps_control(tsf* f, int channel, int controller, int value) {
    return tsf_channel_midi_control(f, channel, controller, value);
}
PS_EXPORT void ps_notes_off(tsf* f) { tsf_note_off_all(f); }
PS_EXPORT void ps_sounds_off(tsf* f) { tsf_reset(f); }
PS_EXPORT void ps_render(tsf* f, float* buffer, int frames) { tsf_render_float(f, buffer, frames, 0); }
PS_EXPORT int ps_active_voices(tsf* f) { return tsf_active_voice_count(f); }
