// PortalAI command options, shared only through this process's environment.
#pragma once
#include <cstdlib>
#include <stdexcept>
#include <string>
inline void portalai_option(const char * key,const std::string & value){
#ifdef _WIN32
    if(_putenv_s(key,value.c_str()))throw std::runtime_error("Cannot set PortalAI option");
#else
    if(setenv(key,value.c_str(),1))throw std::runtime_error("Cannot set PortalAI option");
#endif
}
