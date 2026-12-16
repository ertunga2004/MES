#pragma once
#include <stdint.h>
struct EEPROMFake { uint8_t data[1024]={}; uint8_t read(int n){return data[n];} void update(int n,uint8_t v){data[n]=v;} }; extern EEPROMFake EEPROM;
