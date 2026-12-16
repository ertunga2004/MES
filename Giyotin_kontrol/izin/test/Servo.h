#pragma once
struct Servo { int pos=0; void attach(int){} void write(int p){pos=p;} int read(){return pos;} };
