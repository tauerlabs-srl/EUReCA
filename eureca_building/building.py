"""
This module includes functions to model the building and it includes the Building class
"""

__author__ = "Enrico Prataviera"
__credits__ = ["Enrico Prataviera"]
__license__ = "MIT"
__version__ = "0.1"
__maintainer__ = "Enrico Prataviera"

import copy
import logging
import os

import numpy as np
import pandas as pd

from eureca_building.config import CONFIG
from eureca_building._auxiliary_function_for_monthly_calc import get_monthly_value_from_annual_vector
from eureca_building.thermal_zone import ThermalZone
from eureca_building.pv_system import PV_system
from eureca_building.solar_thermal_system import SolarThermal_Collector
from eureca_building.weather import WeatherFile
from eureca_building.systems import hvac_heating_systems_classes, hvac_cooling_systems_classes, System
from eureca_building.exceptions import SimulationError
# %% Building class
class Building:
    """This class is a wrapper for ThermalZone objects and HVAC objects
    """

    def __init__(self, name: str, thermal_zones_list:list,  model:str = "2C"):
        """Constructor of the building class. Memorizes the attributes by means of properties setter.
        Checks also the validity of some attributes

        Parameters
        ----------
        name : str
            Name of the building
        thermal_zone : list
            list of ThermalZone ibjects objects
        model : str, default 2C
            model to be used: 1C or 2C
        """
        # self.PV_systems=[]
        self.name = name
        self._thermal_zones_list = thermal_zones_list
        self._model = model


    @property
    def _thermal_zones_list(self) -> list:
        return self.__thermal_zones_list

    @_thermal_zones_list.setter
    def _thermal_zones_list(self, value: list):
        try:
            value = list(value)
        except ValueError:
            raise TypeError(f"Building {self.name}, the thermal_zone_list must be a list or a tuple: {type(value)}")
        for tz in value:
            if not isinstance(tz, ThermalZone):
                raise TypeError(f"Building {self.name}, non ThermalZone object in thermal_zones_list. ")
        self.__thermal_zones_list = value

    @property
    def _model(self) -> str:
        return self.__model
    
    @_model.setter
    def _model(self, value: str):
        try:
            value = str(value)
        except ValueError:
            raise TypeError(f"Building {self.name}, the model must be a str: {type(value)}")
        if not value in ["1C","2C"]:
            raise TypeError(f"Building {self.name}, model must be 1C or 2C. Model = {value}")
        self.__model = value

    @property
    def heating_system(self) -> System:
        return self._heating_system

    @heating_system.setter
    def heating_system(self, value: System):
        if not isinstance(value, System):
            raise TypeError(f"Building {self.name}, the heating system must be a System object: {type(value)}")
        self._heating_system = value

    @property
    def cooling_system(self) -> System:
        return self._cooling_system

    @cooling_system.setter
    def cooling_system(self, value: System):
        if not isinstance(value, System):
            raise TypeError(f"Building {self.name}, the cooling system must be a System object: {type(value)}")
        self._cooling_system = value
    
    def set_hvac_system(self, heating_system, cooling_system, **kwargs):
        f"""Sets using roperties the heating and cooling system type (strings)

        Available heating systems: {hvac_heating_systems_classes.keys()}
        Available cooling systems: {hvac_cooling_systems_classes.keys()}

        Parameters
        ----------
        heating_system : str
            string to define building heating system
        cooling_system : str
            string to define building cooling system

        Raises
        ------
        KeyError
            if the heating/cooling system is not included in the available list (See above)
        TypeError
            if the heating system does not comply with the Systems metaclass, which is necessary for simulations

        """
        try:
            self.heating_system = hvac_heating_systems_classes[heating_system](heating_system_key = heating_system, **kwargs)
        except KeyError:
            raise KeyError(f"Building {self.name}, heating system not allowed: current heating system {heating_system}. Available heating systems:\n{hvac_heating_systems_classes.keys()}")
        if not isinstance(self.heating_system, System):
            raise TypeError((f"Building {self.name}, heating system does not comply with System class. The heating system class must be created using System interface"))
        try:
            self.cooling_system = hvac_cooling_systems_classes[cooling_system](cooling_system_key = cooling_system, **kwargs)
        except KeyError:
            raise KeyError(f"Building {self.name}, cooling system not allowed: current cooling system {cooling_system}. Available cooling systems:\n{hvac_cooling_systems_classes.keys()}")
        if not isinstance(self.cooling_system, System):
            raise TypeError((f"Building {self.name}, cooling system does not comply with System class. The cooling system class must be created using System interface"))

        # This overrides the convective and radiative fraction to zone
        for tz in self._thermal_zones_list:
            tz.heating_sigma = self.heating_system.sigma
            tz.cooling_sigma = self.cooling_system.sigma

    def set_hvac_system_capacity(self, weather_object):
        f"""Calls the thermal zone heating and cooling capacity for all themrmal zones (must be run after the calculation of zone loads)

        Parameters
        ----------
        weather_object : eureca_building.weather.WeatherFile
            WeatherFile object to use to simulate 
            

        Raises
        ------
        SimulationError
            if thermal_zone design load calculation has not been carried out yet

        """
        heating_capacity, cooling_capacity = 0. ,0.
        dhw_flow_rate = 0.
        try:
            for tz in self._thermal_zones_list:
                cooling_capacity += tz.design_sensible_cooling_system_power
                heating_capacity += tz.design_heating_system_power
                dhw_flow_rate += tz.domestic_hot_water_volume_flow_rate
        except AttributeError:
            raise SimulationError(f"""
Building {self.name}: set_hvac_system_capacity method can run only after ThermalZones design load is calculated. 
Please run thermal zones design_sensible_cooling_load and design_heating_load
""")
        self.heating_system.set_system_capacity(heating_capacity, weather_object)
        self.cooling_system.set_system_capacity(cooling_capacity, weather_object)
        self.heating_system.set_dhw_design_capacity_tank(dhw_flow_rate, weather_object)

    def add_pv_system(self, weather_obj):

        '''
        PV production
        '''
        building_surface_list=[]
        for tz in self._thermal_zones_list:
            for s in tz._surface_list:
                if s.surface_type=="Roof":
                    building_surface_list.append(s)

        self.pv_system = PV_system(name=f"Bd {self.name} PV system",
                               weatherobject=weather_obj,
                               surface_list=building_surface_list)

    def add_solar_thermal(self, weather_obj):

        dhw_flow_rate = 0.
        try:
            for tz in self._thermal_zones_list:
                dhw_flow_rate += tz.domestic_hot_water_volume_flow_rate.sum()*3600*1000/(CONFIG.ts_per_hour*365)
                
        except AttributeError:
            raise SimulationError(f"""
                                  Building {self.name}: set_hvac_system_capacity method can run only after ThermalZones design load is calculated. 
                                  Please run thermal zones design_sensible_cooling_load and design_heating_load
                                  """)
                      
        building_surface_list=[]
        for tz in self._thermal_zones_list:
            for s in tz._surface_list:
                building_surface_list.append(s)

        # try: 
        self.heating_system.solar_thermal_system=SolarThermal_Collector(name=f"Bd {self.name} ST system",
                                   dhw=dhw_flow_rate,
                                   weatherobject=weather_obj,
                                   surface_list=building_surface_list)
            
        # except AttributeError:
        #     logging.warning(
        #         f"Bd {self.name} : Add solar thermal should be called after a heating system is created. The simulation will neglect the solar thermal")
 
        
    def solve_timestep(self, t: int, weather: WeatherFile):
        """Runs the thermal zone and hvac systems simulation for the timestep t

        Parameters
        ----------
        t : int
            timestep
        weather_object : eureca_building.weather.WeatherFile
            WeatherFile object to use to simulate
        """
        # OPT-O: single-zone fast path — bypasses _thermal_zones_list @property
        # (149k calls/simulate) and tz.air_handling_unit @property (199k calls).
        # For N=1 zones no sum+divide needed; air_t/air_rh read directly.
        # Latent load added twice — preserves original behaviour (bug in upstream).
        _tzl = self.__thermal_zones_list
        if len(_tzl) == 1:
            _tz  = _tzl[0]
            _tz.solve_timestep(t, weather, model=self._model)
            _sl  = _tz.sensible_zone_load
            _ll  = _tz.latent_zone_load
            _ahu = _tz._air_handling_unit   # direct access, bypass @property
            _preh = _ahu.preh_deu_Dem
            if _sl > 0.:
                heat_load = _sl;  cool_load = 0.
            else:
                heat_load = 0.;   cool_load = _sl
            if _preh > 0.:  heat_load += _preh
            else:           cool_load += _preh
            heat_load += _ahu.posth_Dem
            if _ll > 0.:  heat_load += _ll
            else:         cool_load += _ll
            if _ll > 0.:  heat_load += _ll
            else:         cool_load += _ll
            _air_t  = _tz.zone_air_temperature
            _air_rh = _tz.zone_air_rel_humidity
            self.heating_system.solve_system(heat_load, _tz.domestic_hot_water_demand[t], weather, t, _air_t, _air_rh)
            self.cooling_system.solve_system(cool_load, weather, t, _air_t, _air_rh)
            return

        # Multi-zone: original path
        heat_load, dhw_load, cool_load, air_t, air_rh = 0., 0., 0., 0., 0.
        for tz in _tzl:
            tz.solve_timestep(t, weather, model = self._model)
            air_t += tz.zone_air_temperature
            air_rh += tz.zone_air_rel_humidity
            if tz.sensible_zone_load > 0.:
                heat_load += tz.sensible_zone_load
            else:
                cool_load += tz.sensible_zone_load

            if tz.air_handling_unit.preh_deu_Dem > 0.:
                heat_load += tz.air_handling_unit.preh_deu_Dem
            else:
                cool_load += tz.air_handling_unit.preh_deu_Dem
            heat_load += tz.air_handling_unit.posth_Dem

            if tz.latent_zone_load > 0.:
                heat_load += tz.latent_zone_load
            else:
                cool_load += tz.latent_zone_load

            if tz.latent_zone_load > 0.:
                heat_load += tz.latent_zone_load
            else:
                cool_load += tz.latent_zone_load

            dhw_load += tz.domestic_hot_water_demand[t]

        _n = len(_tzl)
        air_t /= _n;  air_rh /= _n
        self.heating_system.solve_system(heat_load, dhw_load, weather, t, air_t, air_rh)
        self.cooling_system.solve_system(cool_load, weather, t, air_t, air_rh)

    def simulate_calibration(self, weather_object: WeatherFile) -> dict:
        """Fast simulation for calibration solver iterations.

        Runs the identical timestep loop as simulate() but accumulates only the
        3 energy carriers needed by the calibration residual computation
        (electricity, gas, district heating) as monthly running sums.
        Returns AnnualCalibrationTotals and MonthlyCalibrationTotals directly —
        no DataFrame, no pandas, no MultiIndex overhead.

        Results are numerically identical to calling simulate() followed by
        _parse_simulation_dataframe() in MasterB's pipeline.py.
        """
        for tz in self._thermal_zones_list:
            tz.reset_init_values()

        _t_start        = CONFIG.start_time_step
        _t_stop         = CONFIG.final_time_step
        _preproc        = 50 * (_t_stop - _t_start) // 365
        _inv_ts         = 1.0 / CONFIG.ts_per_hour

        # Appliances: precomputed outside the loop (vectorised) — kWh per timestep
        _appliances_kwh = (
            np.array([tz.electric_load for tz in self._thermal_zones_list]).sum(axis=0)
            / CONFIG.ts_per_hour / 1000.0
        )

        # Month-of-year array (1–12) for each simulation timestep — computed once, cached
        if not hasattr(self, '_cal_month_arr'):
            self._cal_month_arr = pd.date_range(
                start=CONFIG.start_date,
                periods=CONFIG.number_of_time_steps,
                freq=f"{CONFIG.time_step}s",
            ).month.values
        _months = self._cal_month_arr

        # Per-timestep buffers, not running monthly sums: the aggregation at the end must
        # reproduce the exact summation order of the DataFrame path, or the totals differ in
        # the last bits and the calibration objective is no longer the same function.
        _n_ts   = _t_stop - _t_start
        _elec_t = np.zeros(_n_ts)
        _gas_t  = np.zeros(_n_ts)
        _dh_t   = np.zeros(_n_ts)

        _hs = self.heating_system
        _cs = self.cooling_system

        # OPT-H4: two separate loops — preprocessing (no accumulation) and main
        # (no branch). Eliminates the `if t >= t_start` check from 9960 iterations.
        if len(self._thermal_zones_list) == 1:
            _tz0 = self._thermal_zones_list[0]
            for t in range(_t_start - _preproc, _t_start):   # preprocessing warmup
                self.solve_timestep(t, weather_object)
            for t in range(_t_start, _t_stop):               # main: accumulate directly
                self.solve_timestep(t, weather_object)
                _i = t - _t_start
                # Term order mirrors simulate(): heating + cooling + appliances + AHU.
                _elec_t[_i] = (
                    _hs.electric_consumption / 1000
                    + _cs.electric_consumption / 1000
                    + _appliances_kwh[t]
                    + _tz0.AHU_electric_consumption / 1000 * _inv_ts
                )
                _gas_t[_i] = _hs.gas_consumption / 1.055
                _dh_t[_i]  = _hs.DH_consumption  / 1000
        else:
            for t in range(_t_start - _preproc, _t_start):
                self.solve_timestep(t, weather_object)
            for t in range(_t_start, _t_stop):
                self.solve_timestep(t, weather_object)
                _i = t - _t_start
                _ahu_e = np.array([tz.AHU_electric_consumption / 1000
                                   for tz in self._thermal_zones_list]).sum() * _inv_ts
                _elec_t[_i] = (
                    _hs.electric_consumption / 1000
                    + _cs.electric_consumption / 1000
                    + _appliances_kwh[t]
                    + _ahu_e
                )
                _gas_t[_i] = _hs.gas_consumption / 1.055
                _dh_t[_i]  = _hs.DH_consumption  / 1000

        _idx = pd.date_range(
            start=CONFIG.start_date,
            periods=CONFIG.number_of_time_steps,
            freq=f"{CONFIG.time_step}s",
        )
        def _monthly(arr):
            return {int(m): float(v) for m, v in pd.Series(arr, index=_idx).groupby(_idx.month).sum().items()}

        return {
            "AnnualCalibrationTotals": {
                "total_electricity_kwh":      float(_elec_t.sum()),
                "total_gas_smc":              float(_gas_t.sum()),
                "total_district_heating_kwh": float(_dh_t.sum()),
            },
            "MonthlyCalibrationTotals": {
                "electricity_kwh_by_month":      _monthly(_elec_t),
                "gas_smc_by_month":              _monthly(_gas_t),
                "district_heating_kwh_by_month": _monthly(_dh_t),
            },
        }

    def simulate(self,
                 weather_object: WeatherFile,
                 t_start: int = CONFIG.start_time_step,
                 t_stop: int = CONFIG.final_time_step,
                 preprocessing_ts: int = 50*(CONFIG.final_time_step-CONFIG.start_time_step)//365,
                 output_folder: str = None,
                 output_type: str = "csv",
                 ):
        """Simulate a period and i stores the outputs. Calls solve_timestep method

        Parameters
        ----------
        weather_object : eureca_building.weather.WeatherFile
            WeatherFile object to use to simulate (must be appliad after the calculation of zone loads
        t_start : int (Default first timestep of simulation)
            starting timestep
        t_stop : int (last timestep of simulation)
            stop timestep
        preprocessing_ts : int
            number of preprocessing timesteps
        output_folder : str, default None
            if not None prints building results in the selected folder
        output_type : str, default "csv"
            parquet or csv as output file

        Returns
        ----------
        pandas.DataFrame
            building time step results
        """
        for tz in self._thermal_zones_list:
            tz.reset_init_values()
            
            
        
        results = {
            'TZ Ta [°C]' : np.zeros([CONFIG.number_of_time_steps, len(self._thermal_zones_list)]),
            'TZ To [°C]' : np.zeros([CONFIG.number_of_time_steps, len(self._thermal_zones_list)]),
            'TZ Tmr [°C]' : np.zeros([CONFIG.number_of_time_steps, len(self._thermal_zones_list)]),
            'TZ RH [-]' : np.zeros([CONFIG.number_of_time_steps, len(self._thermal_zones_list)]),
            'TZ sensible load [kW]' : np.zeros([CONFIG.number_of_time_steps, len(self._thermal_zones_list)]),
            'TZ latent load [kW]' : np.zeros([CONFIG.number_of_time_steps, len(self._thermal_zones_list)]),
            'TZ AHU pre heater load [kW]' : np.zeros([CONFIG.number_of_time_steps, len(self._thermal_zones_list)]),
            'TZ AHU post heater load [kW]' : np.zeros([CONFIG.number_of_time_steps, len(self._thermal_zones_list)]),
            'TZ AHU electric load [kW]' : np.zeros([CONFIG.number_of_time_steps, len(self._thermal_zones_list)]),
            'TZ DHW volume flow rate [L/s]' : np.zeros([CONFIG.number_of_time_steps, len(self._thermal_zones_list)]),
            'TZ DHW demand [kW]' : np.zeros([CONFIG.number_of_time_steps, len(self._thermal_zones_list)]),

            'DHW tank charging mode [-]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'DHW tank charge [kWh]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'DHW tank charge [-]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'DHW tank charging rate [kW]' : np.zeros([CONFIG.number_of_time_steps, 1]),

            # 'Storage Tank Charge [%]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Solar Thermal Production [kWh]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Non-Renewable DHW [kWh]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Heating system gas consumption [Sm3]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Heating system oil consumption [L]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Heating system gasoline consumption [L]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Heating system coal consumption [kg]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Heating system wood consumption [kg]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Heating system pellet consumption [kg]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Heating system LPG consumption [kg]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Heating system DH consumption [kWh]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Heating system electric consumption [kWh]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Cooling system electric consumption [kWh]': np.zeros([CONFIG.number_of_time_steps, 1]),
            # 'PV Production [W]': np.zeros([CONFIG.number_of_time_steps, 1]),
            'AHU electric consumption [kWh]': np.zeros([CONFIG.number_of_time_steps, 1]),
            'Appliances electric consumption [kWh]': np.zeros([CONFIG.number_of_time_steps, 1]),
            'Lights electric consumption [kWh]': np.zeros([CONFIG.number_of_time_steps, 1]),
            'Other devices electric consumption [kWh]': np.zeros([CONFIG.number_of_time_steps, 1]),
            'Electric consumption [kWh]':np.zeros([CONFIG.number_of_time_steps, 1]),
            'Primary Energy [kWh]': np.zeros([CONFIG.number_of_time_steps, 1]),
            'Primary Non-Renewable Energy [kWh]': np.zeros([CONFIG.number_of_time_steps, 1]),
            'CO2 Emission [kg CO2]':np.zeros([CONFIG.number_of_time_steps, 1])
        }
        
        
        
        # # Associate solar thermal to the building
        # self.add_solar_thermal(weather_object)

        
        electric_consumption = np.array([tz.electric_load for tz in self._thermal_zones_list]).sum(axis=0) / CONFIG.ts_per_hour
        lights_consumption = np.array([tz.electric_lights for tz in self._thermal_zones_list]).sum(axis=0) / CONFIG.ts_per_hour
        other_devices_consumption = np.array([tz.electric_other_devices for tz in self._thermal_zones_list]).sum(axis=0) / CONFIG.ts_per_hour
        results['Appliances electric consumption [kWh]'][:, 0] = electric_consumption[CONFIG.start_time_step:CONFIG.final_time_step]/1000
        results['Lights electric consumption [kWh]'][:, 0] = lights_consumption[CONFIG.start_time_step:CONFIG.final_time_step]/1000
        results['Other devices electric consumption [kWh]'][:, 0] = other_devices_consumption[CONFIG.start_time_step:CONFIG.final_time_step]/1000

        results['TZ DHW volume flow rate [L/s]'] = 1000 * np.array([tz.domestic_hot_water_volume_flow_rate for tz in self._thermal_zones_list]).T[CONFIG.start_time_step:CONFIG.final_time_step]
        results['TZ DHW demand [kW]'] = np.array([tz.domestic_hot_water_demand for tz in self._thermal_zones_list]).T[CONFIG.start_time_step:CONFIG.final_time_step]/1000

        # OPT-C: hoist dict lookups and HVAC/zone references outside the loop.
        # For the common single-zone case, replace list comprehensions with direct
        # scalar assignment — eliminates ~149k list objects per simulate() call.
        _r_ta       = results['TZ Ta [°C]']
        _r_to       = results['TZ To [°C]']
        _r_tmr      = results['TZ Tmr [°C]']
        _r_rh       = results['TZ RH [-]']
        _r_sens     = results['TZ sensible load [kW]']
        _r_lat      = results['TZ latent load [kW]']
        _r_ahu_pre  = results['TZ AHU pre heater load [kW]']
        _r_ahu_post = results['TZ AHU post heater load [kW]']
        _r_ahu_elec = results['TZ AHU electric load [kW]']
        _r_dhw_mode = results['DHW tank charging mode [-]']
        _r_dhw_perc = results['DHW tank charge [-]']
        _r_dhw_kwh  = results['DHW tank charge [kWh]']
        _r_nonren   = results['Non-Renewable DHW [kWh]']
        _r_solar    = results['Solar Thermal Production [kWh]']
        _r_gas      = results['Heating system gas consumption [Sm3]']
        _r_oil      = results['Heating system oil consumption [L]']
        _r_gasoline = results['Heating system gasoline consumption [L]']
        _r_lpg      = results['Heating system LPG consumption [kg]']
        _r_coal     = results['Heating system coal consumption [kg]']
        _r_wood     = results['Heating system wood consumption [kg]']
        _r_pellet   = results['Heating system pellet consumption [kg]']
        _r_dh       = results['Heating system DH consumption [kWh]']
        _r_elec_h   = results['Heating system electric consumption [kWh]']
        _r_elec_c   = results['Cooling system electric consumption [kWh]']
        _r_ahu_e2   = results['AHU electric consumption [kWh]']
        _hs         = self.heating_system
        _cs         = self.cooling_system
        _has_solar  = hasattr(_hs, 'solar_gain_out')
        _inv_ts     = 1.0 / CONFIG.ts_per_hour
        _single_zone = len(self._thermal_zones_list) == 1

        if _single_zone:
            _tz  = self._thermal_zones_list[0]
            _ahu = _tz.air_handling_unit
            for t in range(t_start - preprocessing_ts, t_stop):
                self.solve_timestep(t, weather_object)
                _i = t - t_start
                _r_ta[_i, 0]       = _tz.zone_air_temperature
                _r_to[_i, 0]       = _tz.zone_operative_temperature
                _r_tmr[_i, 0]      = _tz.zone_mean_radiant_temperature
                _r_rh[_i, 0]       = _tz.zone_air_rel_humidity
                _r_sens[_i, 0]     = _tz.sensible_zone_load / 1000
                _r_lat[_i, 0]      = _tz.latent_zone_load / 1000
                _r_ahu_pre[_i, 0]  = _ahu.preh_deu_Dem / 1000
                _r_ahu_post[_i, 0] = _ahu.posth_Dem / 1000
                _ahu_e             = _tz.AHU_electric_consumption / 1000
                _r_ahu_elec[_i, 0] = _ahu_e
                _r_dhw_mode[_i, 0] = _hs.charging_mode
                _r_dhw_perc[_i, 0] = _hs.dhw_tank_current_charge_perc
                _r_dhw_kwh[_i, 0]  = _hs.dhw_tank_current_charge / 1000
                _r_nonren[_i, 0]   = _hs.dhw_capacity_to_tank / 1000
                _r_solar[_i, 0]    = _hs.solar_gain_out / 1000 if _has_solar else 0
                _r_gas[_i, 0]      = _hs.gas_consumption / 1.055
                _r_oil[_i, 0]      = _hs.oil_consumption
                _r_gasoline[_i, 0] = _hs.gasoline_consumption
                _r_lpg[_i, 0]      = _hs.lpg_consumption
                _r_coal[_i, 0]     = _hs.coal_consumption
                _r_wood[_i, 0]     = _hs.wood_consumption
                _r_pellet[_i, 0]   = _hs.pellet_consumption
                _r_dh[_i, 0]       = _hs.DH_consumption / 1000
                _r_elec_h[_i, 0]   = _hs.electric_consumption / 1000
                _r_elec_c[_i, 0]   = _cs.electric_consumption / 1000
                _r_ahu_e2[_i, 0]   = _ahu_e * _inv_ts
        else:
            for t in range(t_start - preprocessing_ts, t_stop):
                self.solve_timestep(t, weather_object)
                _i = t - t_start
                _r_ta[_i, :]       = [tz.zone_air_temperature for tz in self._thermal_zones_list]
                _r_to[_i, :]       = [tz.zone_operative_temperature for tz in self._thermal_zones_list]
                _r_tmr[_i, :]      = [tz.zone_mean_radiant_temperature for tz in self._thermal_zones_list]
                _r_rh[_i, :]       = [tz.zone_air_rel_humidity for tz in self._thermal_zones_list]
                _r_sens[_i, :]     = [tz.sensible_zone_load / 1000 for tz in self._thermal_zones_list]
                _r_lat[_i, :]      = [tz.latent_zone_load / 1000 for tz in self._thermal_zones_list]
                _r_ahu_pre[_i, :]  = [tz.air_handling_unit.preh_deu_Dem / 1000 for tz in self._thermal_zones_list]
                _r_ahu_post[_i, :] = [tz.air_handling_unit.posth_Dem / 1000 for tz in self._thermal_zones_list]
                _r_ahu_elec[_i, :] = [tz.AHU_electric_consumption / 1000 for tz in self._thermal_zones_list]
                _r_dhw_mode[_i, 0] = _hs.charging_mode
                _r_dhw_perc[_i, 0] = _hs.dhw_tank_current_charge_perc
                _r_dhw_kwh[_i, 0]  = _hs.dhw_tank_current_charge / 1000
                _r_nonren[_i, 0]   = _hs.dhw_capacity_to_tank / 1000
                _r_solar[_i, 0]    = _hs.solar_gain_out / 1000 if _has_solar else 0
                _r_gas[_i, 0]      = _hs.gas_consumption / 1.055
                _r_oil[_i, 0]      = _hs.oil_consumption
                _r_gasoline[_i, 0] = _hs.gasoline_consumption
                _r_lpg[_i, 0]      = _hs.lpg_consumption
                _r_coal[_i, 0]     = _hs.coal_consumption
                _r_wood[_i, 0]     = _hs.wood_consumption
                _r_pellet[_i, 0]   = _hs.pellet_consumption
                _r_dh[_i, 0]       = _hs.DH_consumption / 1000
                _r_elec_h[_i, 0]   = _hs.electric_consumption / 1000
                _r_elec_c[_i, 0]   = _cs.electric_consumption / 1000
                _r_ahu_e2[_i, 0]   = _r_ahu_elec[_i, :].sum() * _inv_ts

        # results[ 'Solar Thermal PRoduction [Wh]'] = np.array(self.heating_system.solar_gain)
        # print((np.max(results['Solar Thermal Production [Wh]'])))
        # Saving results

        tz_labels = [res for res in results.keys() if res.startswith("TZ")]
        bd_labels = [res for res in results.keys() if not res.startswith("TZ")]
        tz_names = [tz.name for tz in self._thermal_zones_list]
        columns_tz = pd.MultiIndex.from_product([tz_labels,tz_names])
        columns_bd = pd.MultiIndex.from_product([bd_labels,[f"Bd {self.name}"]])
        Time_index = pd.date_range(start = CONFIG.start_date,periods = CONFIG.number_of_time_steps, freq = f"{CONFIG.time_step}s")
        tz = pd.DataFrame(0., index = range(CONFIG.number_of_time_steps), columns = columns_tz)
        bd = pd.DataFrame(0., index = range(CONFIG.number_of_time_steps), columns = columns_bd)
        total = pd.concat([bd, tz], axis=1)
        for tz_result_label in tz_labels:
            total[tz_result_label] = results[tz_result_label]
        for bd_result_label in bd_labels:
            total[bd_result_label] = results[bd_result_label]
        total.index=Time_index    
        total['Electric consumption [kWh]'] += total["Heating system electric consumption [kWh]"]\
                + total["Cooling system electric consumption [kWh]"] \
                + total["Appliances electric consumption [kWh]"] \
                + total['AHU electric consumption [kWh]']

        # Associate PV to the building
        if hasattr(self, 'pv_system'):
            pv_production=self.pv_system.pv_production()
            [BatteryState , tobattery, frombattery, togrid, fromgrid, directsolar]=self.pv_system.Battery_charge(electricity=1000*total['Electric consumption [kWh]'].iloc[:, 0].values,pv_prod=pv_production)
            for x in [BatteryState , tobattery, frombattery, togrid, fromgrid, directsolar]:
                x = x * 1000
        else:
            pv_production = 0.
            [BatteryState, tobattery, frombattery, togrid, fromgrid, directsolar] = [np.zeros(results["Heating system gas consumption [Sm3]"][:, 0].shape) for _ in range(6)]
            fromgrid = 1000* total[("Electric consumption [kWh]", f"Bd {self.name}")].values
            togrid = 0.
        
        total["PV production [kWh]",f"Bd {self.name}"]=pv_production/1000
        total["Battery State [%]",f"Bd {self.name}"]=BatteryState
        total["Given to Batteries [kWh]",f"Bd {self.name}"]=tobattery/1000
        
        total["Taken from the Batteries [kWh]",f"Bd {self.name}"]=frombattery/1000
        total["Given to Grid [kWh]",f"Bd {self.name}"]=togrid/1000
        total["Taken from the Gird [kWh]",f"Bd {self.name}"]=fromgrid/1000
        total["directly from the PV [kWh]",f"Bd {self.name}"]=directsolar/1000
        total["PV System self consumption",f"Bd {self.name}"]=(frombattery+directsolar)/(fromgrid+frombattery+directsolar)

        try:
            total["Primary Energy [kWh]",f"Bd {self.name}"] = total["Primary Energy [kWh]",f"Bd {self.name}"]+results['Solar Thermal Production [kWh]'][:, 0]
        except AttributeError:
            total["Primary Energy [kWh]",f"Bd {self.name}"] = total["Primary Energy [kWh]",f"Bd {self.name}"]
            
        
                                                        
        # Fattori di Emissione from ISPRA 2024 https://emissioni.sina.isprambiente.it/news/
        total["CO2 Emission [kg CO2]",f"Bd {self.name}"]= (1.95 * 612 / 277778000 * fromgrid \
                                                        +1.05 * 1.055* 11.200 * 58.9 / 277778 * results ["Heating system gas consumption [Sm3]"][:, 0]  \
                                                        +1.07 * 9.333 * 74.1 / 277778 * results ["Heating system oil consumption [L]"][:, 0] \
                                                        +1.10 * 8.140 * 932 / 277778 * results ["Heating system coal consumption [kg]"][:, 0] \
                                                        +1.00 * 4.860 * 88.9 / 277778 * results ["Heating system wood consumption [kg]"][:, 0] \
                                                        +0.00 * directsolar)*1000*60
                                                        
         
        #total = pd.concat([total, pv_production], axis=1)
        #pv_production=tz.pv_production.interpolate(method="time")
        # if output_folder != None:
        #     if not os.path.isdir(output_folder):
        #         os.mkdir(output_folder)
        #     if output_type == 'csv':
        #         total.to_csv(os.path.join(output_folder, f"Results {self.name}.csv"), float_format='%.2f', index = False, sep =";")
        #     elif output_type == 'parquet':
        #         total.to_parquet(os.path.join(output_folder, f"Results {self.name}.parquet.snappy"), engine="pyarrow", compression = "snappy")
        #     else:
        #         raise KeyError(f"Building simulation: output file type can be either 'csv' or 'parquet'. Current output type: {output_type}")
                
        results.update({
            'Gas Primary Non-Renewable Energy [kWh]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Oil Primary Non-Renewable Energy [kWh]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Wood Primary Non-Renewable Energy [kWh]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Coal Primary Non-Renewable Energy [kWh]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Solar Primary Non-Renewable Energy [kWh]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Grid Electricity Primary Non-Renewable Energy [kWh]' : np.zeros([CONFIG.number_of_time_steps, 1]),
        
            'Gas Primary Renewable Energy [kWh]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Oil Primary Renewable Energy [kWh]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Wood Primary Renewable Energy [kWh]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Coal Primary Renewable Energy [kWh]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Solar Primary Renewable Energy [kWh]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Grid Electricity Primary Renewable Energy [kWh]' : np.zeros([CONFIG.number_of_time_steps, 1]),
        
            'Gas CO2 Emission Scope 1 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Oil CO2 Emission Scope 1 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Wood CO2 Emission Scope 1 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Coal CO2 Emission Scope 1 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Solar CO2 Emission Scope 1 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Grid CO2 Emission Scope 1 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
        
            'Gas CO2 Emission Scope 2 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Oil CO2 Emission Scope 2 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Wood CO2 Emission Scope 2 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Coal CO2 Emission Scope 2 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Solar CO2 Emission Scope 2 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Grid CO2 Emission Scope 2 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
        
            'Gas CO2 Emission Scope 3 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Oil CO2 Emission Scope 3 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Wood CO2 Emission Scope 3 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Coal CO2 Emission Scope 3 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Solar CO2 Emission Scope 3 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
            'Grid CO2 Emission Scope 3 [kg CO2]' : np.zeros([CONFIG.number_of_time_steps, 1]),
        })
                
        # SCOPE 1 direct burns from ISPRA 
        # SCOPE 2 Elec from ISPRA 
        # SCOPE 2 direct burns form 
        # SCOPE 3 from IPCC :  GAS // Gas transport for heating and processes Residential and Industrial Sector
        # OIL: oil Refinement and transport for household usage 
        # COAL: Hard Coal Stove burn 
        # From Slovenian https://doi.org/10.1016/j.scitotenv.2019.06.420 // Life cycle assessment of wood split logs. 
        # From IEA report, upstream electricty grid 
        # From IEA Report on PV life cycle
                
        total["Gas Primary Non-Renewable Energy [kWh]",f"Bd {self.name}"]=1.05 * 11.200 *1.055* results ["Heating system gas consumption [Sm3]"][:, 0]
        total["Oil Primary Non-Renewable Energy [kWh]",f"Bd {self.name}"]=1.07 * 9.333 * results ["Heating system oil consumption [L]"][:, 0] 
        total["Wood Primary Non-Renewable Energy [kWh]",f"Bd {self.name}"]=0.20 * 4.860 * results ["Heating system wood consumption [kg]"][:, 0]
        total["Coal Primary Non-Renewable Energy [kWh]",f"Bd {self.name}"]=1.10 * 8.140 * results ["Heating system coal consumption [kg]"][:, 0]
        total["Solar Primary Non-Renewable Energy [kWh]",f"Bd {self.name}"]=0
        total["Grid Electricity Primary Non-Renewable Energy [kWh]",f"Bd {self.name}"]=1.95 * total["Taken from the Gird [kWh]",f"Bd {self.name}"]
        total["Gas Primary Renewable Energy [kWh]",f"Bd {self.name}"]=0
        total["Oil Primary Renewable Energy [kWh]",f"Bd {self.name}"]=0
        total["Wood Primary Renewable Energy [kWh]",f"Bd {self.name}"]=0
        total["Coal Primary Renewable Energy [kWh]",f"Bd {self.name}"]=0
        total["Solar Primary Renewable Energy [kWh]",f"Bd {self.name}"]= +1.00 * directsolar/100
        total["Grid Electricity Primary Renewable Energy [kWh]"]=0.47 * total["Taken from the Gird [kWh]",f"Bd {self.name}"]
        total["Gas CO2 Emission Scope 1 [kg CO2]",f"Bd {self.name}"]=1.05 * 1.055* 11.200 * 58.9 / 27777 * results ["Heating system gas consumption [Sm3]"][:, 0] /1000*60
        total["Oil CO2 Emission Scope 1 [kg CO2]",f"Bd {self.name}"]=1.07 * 9.333 * 741 / 27777 * results ["Heating system oil consumption [L]"][:, 0]/1000*60
        total["Wood CO2 Emission Scope 1 [kg CO2]",f"Bd {self.name}"]=1.00 * 4.860 * 889 / 27777 * results ["Heating system wood consumption [kg]"][:, 0]/1000*60
        total["Coal CO2 Emission Scope 1 [kg CO2]",f"Bd {self.name}"]=1.10 * 8.140 * 932 / 27777 * results ["Heating system coal consumption [kg]"][:, 0]/1000*60
        total["Solar CO2 Emission Scope 1 [kg CO2]",f"Bd {self.name}"]= 0
        total["Grid  CO2 Emission Scope 1 [kg CO2]"]= 0 * fromgrid/1000*60
        total["Gas CO2 Emission Scope 2 [kg CO2]",f"Bd {self.name}"]=0
        total["Oil CO2 Emission Scope 2 [kg CO2]",f"Bd {self.name}"]=0
        total["Wood CO2 Emission Scope 2 [kg CO2]",f"Bd {self.name}"]=0
        total["Coal CO2 Emission Scope 2 [kg CO2]",f"Bd {self.name}"]=0
        total["Solar CO2 Emission Scope 2 [kg CO2]",f"Bd {self.name}"]=0.00 * directsolar/1000*60
        total["Grid  CO2 Emission Scope 2 [kg CO2]"]=0.4164 * total["Taken from the Gird [kWh]",f"Bd {self.name}"]
        total["Gas CO2 Emission Scope 3 [kg CO2]",f"Bd {self.name}"]=1.05 * 1.055* 11.200 * 12.3 / 27777 * results ["Heating system gas consumption [Sm3]"][:, 0] /1000*60
        total["Oil CO2 Emission Scope 3 [kg CO2]",f"Bd {self.name}"]=1.07 * 9.333 * 12 / 27777 * results ["Heating system oil consumption [L]"][:, 0]/1000*60
        total["Wood CO2 Emission Scope 3 [kg CO2]",f"Bd {self.name}"]=1.00 * 4.860 * 32 / 27777 * results ["Heating system wood consumption [kg]"][:, 0]/1000*60
        total["Coal CO2 Emission Scope 3 [kg CO2]",f"Bd {self.name}"]=1.10 * 8.140 * 93.2 / 27777 * results ["Heating system coal consumption [kg]"][:, 0]/1000*60
        total["Solar CO2 Emission Scope 3 [kg CO2]",f"Bd {self.name}"]=0.020 *0.00001* directsolar/1000*60
        total["Grid  CO2 Emission Scope 3 [kg CO2]"]=0.2*0.4164 * total["Taken from the Gird [kWh]",f"Bd {self.name}"]
        # in case of static renewable energy factor:
        total["Primary Non-Renewable Energy [kWh]",f"Bd {self.name}"]=total["Gas Primary Non-Renewable Energy [kWh]",f"Bd {self.name}"]\
            +        total["Oil Primary Non-Renewable Energy [kWh]",f"Bd {self.name}"]\
            +        total["Wood Primary Non-Renewable Energy [kWh]",f"Bd {self.name}"]\
             +       total["Coal Primary Non-Renewable Energy [kWh]",f"Bd {self.name}"]\
              +      total["Solar Primary Non-Renewable Energy [kWh]",f"Bd {self.name}"]\
                +    total["Grid Electricity Primary Non-Renewable Energy [kWh]",f"Bd {self.name}"]
                                                        
                                                        
        total["Primary Energy [kWh]",f"Bd {self.name}"]= total["Primary Non-Renewable Energy [kWh]",f"Bd {self.name}"]\
            +total["Gas Primary Renewable Energy [kWh]",f"Bd {self.name}"]\
                +        total["Oil Primary Renewable Energy [kWh]",f"Bd {self.name}"]\
                +        total["Wood Primary Renewable Energy [kWh]",f"Bd {self.name}"]\
                 +       total["Coal Primary Renewable Energy [kWh]",f"Bd {self.name}"]\
                  +      total["Solar Primary Renewable Energy [kWh]",f"Bd {self.name}"]\
                     +   total["Grid Electricity Primary Renewable Energy [kWh]"]
        
        if output_folder != None:
            if not os.path.isdir(output_folder):
                os.mkdir(output_folder)
            if output_type == 'csv':
                total.to_csv(os.path.join(output_folder, f"Results {self.name}.csv"), float_format='%.2f', index = False, sep =";")
            elif output_type == 'parquet':
                total.to_parquet(os.path.join(output_folder, f"Results {self.name}.parquet.snappy"), engine="pyarrow", compression = "snappy")
            else:
                raise KeyError(f"Building simulation: output file type can be either 'csv' or 'parquet'. Current output type: {output_type}")
        return total

    def simulate_quasi_steady_state(self,
                 weather_object : WeatherFile,
                 output_folder: str = None,
                 output_type: str = "csv",
                 ):
        """Simulate a period and i stores the outputs. Calls solve_timestep method

        Parameters
        ----------
        weather_object : eureca_building.weather.WeatherFile
            WeatherFile object to use to simulate (must be appliad after the calculation of zone loads
        output_folder : str, default None
            if not None prints building results in the selected folder
        output_type : str, default "csv"
            parquet or csv as output file

        Returns
        ----------
        pandas.DataFrame
            building time step results
        """
        for tz in self._thermal_zones_list:
            tz.reset_init_values()

        results = {}

        electric_consumption = np.array([tz.electric_load for tz in self._thermal_zones_list]).sum(
            axis=0) / CONFIG.ts_per_hour # Wh
        other_devices_consumption = np.array([tz.electric_other_devices for tz in self._thermal_zones_list]).sum(
            axis=0) / CONFIG.ts_per_hour # Wh
        lights_consumption = np.array([tz.electric_lights for tz in self._thermal_zones_list]).sum(
            axis=0) / CONFIG.ts_per_hour # Wh

        results['Appliances electric consumption [Wh]'] = get_monthly_value_from_annual_vector(electric_consumption,
        method='sum')
        results['Lights electric consumption [Wh]'] = get_monthly_value_from_annual_vector(lights_consumption,
        method='sum')
        results['Other devices electric consumption [Wh]'] = get_monthly_value_from_annual_vector(other_devices_consumption,
        method='sum')

        DHW_Demand = np.array([tz.domestic_hot_water_demand for tz in self._thermal_zones_list]).T.sum(axis = 1) / CONFIG.ts_per_hour
        DHW_Demand = get_monthly_value_from_annual_vector(DHW_Demand,method='sum')

        heat_demand = np.array([0]*12)
        cool_demand = np.array([0]*12)
        for tz in self._thermal_zones_list:
            tz.solve_quasisteadystate_method(weather_object)
            shd = np.clip(tz.heat_sensible_zone_demand_qss_method, 0, None)*1000 # Wh
            lhd = np.clip(tz.heat_latent_zone_demand_qss_method, 0, None)*1000 # Wh
            sad = np.clip(tz.sensible_AHU_demand_qss_method, 0, None)*1000 # Wh
            lad = np.clip(tz.latent_AHU_demand_qss_method, 0, None)*1000 # Wh
            heat_demand = heat_demand + shd + lhd + sad + lad

            shd = np.clip(tz.cool_sensible_zone_demand_qss_method, None, 0)*1000 # Wh
            lhd = np.clip(tz.cool_latent_zone_demand_qss_method, None, 0)*1000 # Wh
            sad = np.clip(tz.sensible_AHU_demand_qss_method, None, 0)*1000 # Wh
            lad = np.clip(tz.latent_AHU_demand_qss_method, None, 0)*1000 # Wh
            cool_demand = cool_demand + shd + lhd + sad + lad

        try:
            self.heating_system.solve_quasi_steady_state(heat_demand, DHW_Demand)
        except AttributeError:
            raise AttributeError("Heating system not allowed. If solving with quasi steady state, heating system must have a quasi steady state method solution... ")
        try:
            self.cooling_system.solve_quasi_steady_state(cool_demand)
        except AttributeError:
            raise AttributeError("Cooling system not allowed. If solving with quasi steady state, cooling system must have a quasi steady state method solution... ")

        results['TZ heating demand [Wh]'] = heat_demand
        results['TZ cooling demand [Wh]'] = cool_demand
        results['TZ DHW demand [Wh]'] = DHW_Demand

        results['Heating system gas consumption [Sm3]'] = self.heating_system.gas_consumption
        results['Heating system oil consumption [L]'] = self.heating_system.oil_consumption
        results['Heating system coal consumption [kg]'] = self.heating_system.coal_consumption
        results['Heating system wood consumption [kg]'] = self.heating_system.wood_consumption
        results['Heating system pellet consumption [kg]'] = self.heating_system.pellet_consumption
        results['Heating system DH consumption [kWh]'] = self.heating_system.DH_consumption/1000
        results['Heating system electric consumption [kWh]'] = self.heating_system.electric_consumption/1000
        results['Cooling system electric consumption [kWh]'] = self.cooling_system.electric_consumption/1000

        results = pd.DataFrame(results)

        # total = pd.concat([total, pv_production], axis=1)
        # pv_production=tz.pv_production.interpolate(method="time")
        if output_folder != None:
            if not os.path.isdir(output_folder):
                os.mkdir(output_folder)
            if output_type == 'csv':
                results.to_csv(os.path.join(output_folder, f"Results {self.name}.csv"), float_format='%.2f', index=False,
                             sep=";")
            elif output_type == 'parquet':
                results.to_parquet(os.path.join(output_folder, f"Results {self.name}.parquet.snappy"), engine="pyarrow",
                                 compression="snappy")
            else:
                raise KeyError(
                    f"Building simulation: output file type can be either 'csv' or 'parquet'. Current output type: {output_type}")

        return results

    def get_geojson_feature_parser(self):
        """Function to get the json dictionary of building properties to stamp the output geojson

        Returns
        ----------
        dict
            dict with some info of the building
        """

        floors = []

        for s in self._thermal_zones_list[0]._surface_list:
            if s.surface_type == "GroundFloor":
                vtxs = s._vertices
                vtxs = [[vtx[0], vtx[1]] for vtx in vtxs]
                floors.append(vtxs)

        return {
            "type": "Feature",
            "properties": {
                "id": self.name,
                "new_id": self.name,
                "Name": self.name,
                },
            "geometry":{
                "type": "MultiPolygon",
                "coordinates": [floors]
            }
        }
    


