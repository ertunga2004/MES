#pragma once
#include <stdint.h>
#include <stddef.h>
inline bool kopruIzinAcmaKabul(uint32_t simdi, uint32_t abone) { return (uint32_t)(simdi - abone) >= 1500; }
inline bool kopruKapamaTekrari(bool acik, int nano, uint32_t simdi, uint32_t son) { return !acik && nano != 0 && (uint32_t)(simdi - son) >= 1000; }
inline bool kopruMesKapamaGonder(int nano) { return nano != 0; }
inline bool kopruKapamaGerekli(bool mes, bool acik, int nano) { return !mes || acik || kopruMesKapamaGonder(nano); }
inline bool kopruYazilabilir(size_t yer, size_t uzunluk) { return yer >= uzunluk; }
inline bool kopruBekciYenile(bool izin, bool kuyrukta) { return izin && kuyrukta; }
