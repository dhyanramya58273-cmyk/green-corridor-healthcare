"""Pydantic v2 Request & Response Schemas — Green Corridor (Healthcare)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field, field_validator

from .enums import (
    EmergencyPriority,
    GpsSource,
    GpsState,
    HospitalAckStatus,
    HospitalReadinessStatus,
    MissionStage,
    MissionStatus,
    MissionType,
    UserRole,
)


class LoginRequest(BaseModel):
    staff_id: str = Field(min_length=2, max_length=64)
    password: str = Field(min_length=4, max_length=128)
    hospital_id: Optional[str] = Field(default=None, max_length=64)


class RefreshTokenRequest(BaseModel):
    refresh_token: str = Field(min_length=10)


class AuthUserOut(BaseModel):
    id: str
    staff_id: str
    full_name: str
    role: UserRole
    organization_id: str
    assigned_ambulance_id: Optional[str] = None
    assigned_ambulance_code: Optional[str] = None
    assigned_registration: Optional[str] = None
    assigned_gps_device_id: Optional[str] = None
    assigned_hospital_id: Optional[str] = None
    assigned_hospital_name: Optional[str] = None


class AuthSessionOut(BaseModel):
    access_token: str
    refresh_token: Optional[str] = None
    expires_in: Optional[int] = None
    user: AuthUserOut


class GpsTelemetryIn(BaseModel):
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    speed_mps: Optional[float] = Field(default=None, ge=0.0, le=80.0)
    heading: Optional[float] = Field(default=None, ge=0.0, le=360.0)
    accuracy_m: Optional[float] = Field(default=None, ge=0.0, le=5000.0)
    gps_source: GpsSource = GpsSource.SMARTPHONE_GPS
    recorded_at: datetime

    @field_validator("latitude", "longitude")
    @classmethod
    def check_not_null_island(cls, v: float) -> float:
        if v == 0.0:
            raise ValueError("Invalid coordinate value 0.0")
        return v


class GpsTelemetryOut(BaseModel):
    ambulance_id: str
    latitude: float
    longitude: float
    speed_kmh: Optional[float] = None
    speed_display: str
    speed_is_derived: bool = False
    heading: Optional[float] = None
    accuracy_m: Optional[float] = None
    hdop: Optional[float] = None
    device_id: Optional[str] = None
    is_simulated: bool = False
    gps_source: GpsSource
    gps_state: GpsState
    recorded_at: datetime
    received_at: datetime


class DeviceTelemetryIn(BaseModel):
    device_id: str = Field(min_length=3, max_length=64)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    speed_kmh: Optional[float] = Field(default=None, ge=0.0, le=180.0)
    heading: Optional[float] = Field(default=None, ge=0.0, le=360.0)
    fix_valid: bool = True
    accuracy_m: Optional[float] = Field(default=None, ge=0.0, le=5000.0)
    hdop: Optional[float] = Field(default=None, ge=0.0, le=50.0)
    recorded_at: datetime
    sequence_number: int = Field(ge=1)
    firmware_version: Optional[str] = Field(default=None, max_length=32)
    is_simulated: bool = False

    @field_validator("latitude", "longitude")
    @classmethod
    def check_not_zero(cls, v: float) -> float:
        if v == 0.0:
            raise ValueError("Invalid coordinate value 0.0")
        return v


class GpsSourceStatusOut(BaseModel):
    ambulance_id: str
    assigned_device_id: Optional[str] = None
    device_connected: bool = False
    is_simulated: bool = False
    active_gps_source: Optional[GpsSource] = None
    gps_state: GpsState = GpsState.UNAVAILABLE
    status_label: str = "GPS unavailable"
    last_device_communication_at: Optional[datetime] = None
    last_phone_communication_at: Optional[datetime] = None
    signal_quality: Optional[str] = None
    latest_location: Optional[GpsTelemetryOut] = None


class RoutePreviewRequest(BaseModel):
    origin_lat: float = Field(ge=12.5, le=13.5)
    origin_lng: float = Field(ge=77.2, le=78.1)
    hospital_id: str = Field(min_length=3, max_length=64)


class RouteStepOut(BaseModel):
    instruction: str
    maneuver_type: str = "continue"
    modifier: Optional[str] = None
    road_name: str = ""
    distance_m: float = 0.0
    duration_sec: float = 0.0
    lat: Optional[float] = None
    lng: Optional[float] = None


class RoutePreviewOut(BaseModel):
    hospital_id: str
    hospital_name: str
    distance_meters: float
    distance_km: float
    eta_minutes: int
    eta_label: str
    actual_speed_kmh: Optional[float] = None
    actual_speed_display: str
    coordinates: List[List[float]]
    steps: List[RouteStepOut] = Field(default_factory=list)
    routing_source: str = "OSRM"
    live_traffic_included: bool = False


class MissionActivateRequest(BaseModel):
    mission_type: MissionType
    emergency_priority: EmergencyPriority
    destination_hospital_id: Optional[str] = None
    origin_lat: Optional[float] = Field(default=None, ge=12.5, le=13.5)
    origin_lng: Optional[float] = Field(default=None, ge=77.2, le=78.1)


class StartTransportRequest(BaseModel):
    destination_hospital_id: str = Field(min_length=3, max_length=64)


class MissionCancelRequest(BaseModel):
    reason: Optional[str] = Field(default="Driver cancelled", max_length=240)


class MissionPriorityUpdateRequest(BaseModel):
    emergency_priority: EmergencyPriority
    reason: Optional[str] = Field(default=None, max_length=240)


class PriorityChangeOut(BaseModel):
    mission_id: str
    previous_priority: EmergencyPriority
    new_priority: EmergencyPriority
    changed_by: str
    changed_at: datetime
    reason: Optional[str] = None


class MissionOut(BaseModel):
    id: str
    mission_code: str
    ambulance_id: str
    ambulance_code: str
    vehicle_registration: str
    driver_id: str
    driver_name: str
    organization_id: str
    mission_type: MissionType
    emergency_priority: EmergencyPriority
    mission_stage: MissionStage
    destination_hospital_id: Optional[str] = None
    destination_hospital_name: Optional[str] = None
    status: MissionStatus
    revision: int
    started_at: datetime
    emergency_arrival_at: Optional[datetime] = None
    patient_pickup_at: Optional[datetime] = None
    hospital_arrival_at: Optional[datetime] = None
    hospital_ack_status: Optional[HospitalAckStatus] = None
    hospital_ack_at: Optional[datetime] = None
    patient_handover_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    cancelled_at: Optional[datetime] = None
    route: Optional[RoutePreviewOut] = None
    priority_history: List[PriorityChangeOut] = Field(default_factory=list)


class FleetAmbulanceOut(BaseModel):
    ambulance_id: str
    ambulance_code: str
    vehicle_registration: str
    vehicle_name: str
    operational_status: str
    driver_id: Optional[str] = None
    driver_name: Optional[str] = None
    active_mission: Optional[MissionOut] = None
    latest_location: Optional[GpsTelemetryOut] = None
    eta_minutes: Optional[int] = None
    eta_label: Optional[str] = None
    remaining_distance_km: Optional[float] = None


class HospitalOut(BaseModel):
    id: str
    hospital_name: str
    short_name: str
    area: str
    address: str
    category: str
    is_specialist: bool
    advisory_note: Optional[str] = None
    latitude: float
    longitude: float
    verification_source: str
    verification_status: str
    is_active: bool = True
    bed_availability: str = "Unavailable"


class HospitalAvailabilityIn(BaseModel):
    emergency_readiness: HospitalReadinessStatus = HospitalReadinessStatus.READY
    available_beds: Optional[int] = Field(default=None, ge=0, le=5000)
    icu_beds_available: Optional[int] = Field(default=None, ge=0, le=1000)
    notes: Optional[str] = Field(default=None, max_length=240)


class HospitalAvailabilityOut(BaseModel):
    hospital_id: str
    hospital_name: str
    emergency_readiness: HospitalReadinessStatus = HospitalReadinessStatus.NOT_REPORTED
    readiness_label: str = "Not reported"
    available_beds: Optional[int] = None
    icu_beds_available: Optional[int] = None
    notes: Optional[str] = None
    updated_by_staff_id: Optional[str] = None
    updated_at: Optional[datetime] = None


class HospitalAckRequest(BaseModel):
    note: Optional[str] = Field(default=None, max_length=240)


class IncomingAmbulanceOut(BaseModel):
    mission_id: str
    mission_code: str
    ambulance_id: str
    ambulance_code: str
    vehicle_registration: str
    emergency_priority: EmergencyPriority
    mission_stage: MissionStage
    status: MissionStatus
    destination_hospital_id: str
    destination_hospital_name: str
    remaining_distance_km: Optional[float] = None
    eta_minutes: Optional[int] = None
    eta_label: Optional[str] = None
    hospital_ack_status: HospitalAckStatus = HospitalAckStatus.PENDING
    hospital_ack_at: Optional[datetime] = None
    hospital_arrival_at: Optional[datetime] = None
    patient_handover_at: Optional[datetime] = None
    started_at: datetime
    priority_history: List[PriorityChangeOut] = Field(default_factory=list)


class OfficerHospitalOverviewOut(BaseModel):
    id: str
    hospital_name: str
    short_name: str
    area: str
    address: str
    category: str
    latitude: float
    longitude: float
    incoming_ambulance_count: int = 0
    availability: HospitalAvailabilityOut


class HealthOut(BaseModel):
    status: str
    environment: str
    supabase_configured: bool
    admin_configured: bool
    database_configured: bool
    osrm_configured: bool
    phase: str = "Phase 2"
    details: Dict[str, Any] = Field(default_factory=dict)
