#pragma once
#include <stdint.h>
#include <string>
#include <sstream>
#define HIGH 1
#define LOW 0
#define INPUT_PULLUP 2
#define HEX 16
struct __FlashStringHelper {};
#define F(x) reinterpret_cast<const __FlashStringHelper *>(x)
extern uint32_t simtime; extern int pinval[20]; extern std::string input,output; extern uint32_t inject_at; extern std::string injected;
inline uint32_t millis(){return simtime;} inline void delay(unsigned long x){simtime+=x;if(inject_at && simtime>=inject_at){input+=injected; inject_at=0;}} inline void pinMode(int,int){} inline int digitalRead(int p){return pinval[p];}
struct SerialFake { void begin(int){} int available(){return input.size();} char read(){char c=input[0]; input.erase(0,1);return c;} void print(const __FlashStringHelper *p){output+=(const char*)p;} void print(const char *p){output+=p;} template<class T> void print(T n){output+=std::to_string(n);} template<class T> void print(T n,int){std::ostringstream o;o<<std::hex<<n;output+=o.str();} template<class T> void println(T n){print(n);output+='\n';} template<class T> void println(T n,int b){print(n,b);output+='\n';} }; extern SerialFake Serial;
