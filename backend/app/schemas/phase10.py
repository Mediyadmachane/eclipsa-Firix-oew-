from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

RoleLiteral = Literal["ADMIN", "EMERGENCY_TEAM", "CITIZEN"]
InterventionStatusLiteral = Literal[
    "ASSIGNED",
    "ACKNOWLEDGED",
    "EN_ROUTE",
    "ON_SITE",
    "IN_PROGRESS",
    "COMPLETED",
    "CANCELLED",
]


class UserOut(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    is_active: bool
    assigned_region: str | None = None
    preferred_region: str | None = None
    preferred_language: str | None = "en"
    phone: str | None = None
    team_id: int | None = None
    team_code: str | None = None
    team_name: str | None = None
    is_leader: bool = False
    created_at: datetime
    last_login_at: datetime | None = None


class RegisterCitizenRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    full_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    preferred_region: str | None = None
    phone: str | None = None


class LoginRequest(BaseModel):
    email: str
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class UpdateProfileRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    preferred_region: str | None = None
    preferred_language: Literal["en", "fr", "ar"] | None = None
    phone: str | None = None


class ChangePasswordRequest(BaseModel):
    current_password: str
    new_password: str = Field(min_length=8, max_length=128)


class AdminCreateUserRequest(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    full_name: str = Field(min_length=2, max_length=255)
    password: str = Field(min_length=8, max_length=128)
    role: RoleLiteral
    assigned_region: str | None = None
    preferred_region: str | None = None
    preferred_language: str | None = "en"
    phone: str | None = None
    team_id: int | None = None
    is_leader: bool = False


class AdminUpdateUserRequest(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=255)
    role: RoleLiteral | None = None
    is_active: bool | None = None
    assigned_region: str | None = None
    team_id: int | None = None
    is_leader: bool | None = None


class DetectionDateBucketOut(BaseModel):
    date: str
    total: int
    wildfire: int


class AdminStatsOut(BaseModel):
    total_detections: int
    active_incidents: int
    confirmed_incidents: int
    critical_incidents: int
    threatened_zones: int
    total_alerts: int
    unacknowledged_alerts: int
    available_teams: int
    active_interventions: int
    pending_requests: int
    active_uav_missions: int
    published_warnings: int
    pending_field_reports: int
    pending_citizen_reports: int
    total_users: int
    latest_detection_at: datetime | None = None
    detections_by_date: list[DetectionDateBucketOut] = Field(default_factory=list)


class AdminCreateTeamRequest(BaseModel):
    team_code: str = Field(min_length=3, max_length=64)
    name: str = Field(min_length=2, max_length=255)
    station_lat: float = Field(ge=-90.0, le=90.0)
    station_lon: float = Field(ge=-180.0, le=180.0)


class AssignTeamMemberRequest(BaseModel):
    user_id: int
    is_leader: bool = False


class TeamMembershipInfoOut(BaseModel):
    team_id: int
    team_code: str
    team_name: str
    status: str
    is_leader: bool
    assigned_incident_id: int | None = None
    eta_min: float | None = None
    region: str | None = None
    station_lat: float | None = None
    station_lon: float | None = None
    updated_at: datetime | None = None


class CreateInterventionRequest(BaseModel):
    incident_id: int
    team_id: int
    notes: str | None = None


class UpdateInterventionStatusRequest(BaseModel):
    status: InterventionStatusLiteral
    comment: str | None = None


class InterventionOut(BaseModel):
    id: int
    incident_id: int
    incident_code: str
    incident_name: str
    incident_severity: str
    team_id: int
    team_code: str
    team_name: str
    status: str
    notes: str | None = None
    created_at: datetime
    updated_at: datetime


class InterventionHistoryOut(BaseModel):
    id: int
    intervention_id: int
    changed_by_email: str | None = None
    previous_status: str | None = None
    new_status: str
    comment: str | None = None
    created_at: datetime


class CreateVoluntaryRequest(BaseModel):
    incident_id: int
    message: str | None = None


class ReviewVoluntaryRequest(BaseModel):
    review_note: str | None = None


class InterventionRequestOut(BaseModel):
    id: int
    incident_id: int
    incident_code: str
    team_id: int
    team_code: str
    team_name: str
    requested_by_email: str | None = None
    status: str
    message: str | None = None
    review_note: str | None = None
    created_at: datetime
    reviewed_at: datetime | None = None


class CreateFieldReportRequest(BaseModel):
    title: str | None = Field(default=None, max_length=255)
    category: str = Field(default="FIELD_OBSERVATION", max_length=64)
    description: str = Field(min_length=3)
    observed_at: datetime | None = None
    notes: str | None = None
    save_as_draft: bool = False


class ReviewReportRequest(BaseModel):
    review_status: Literal["PENDING", "UNDER_REVIEW", "REVIEWED", "REVISION_REQUESTED", "CLOSED"]
    admin_feedback: str | None = None
    incident_id: int | None = None


class FieldReportOut(BaseModel):
    id: int
    incident_id: int
    incident_code: str | None = None
    intervention_id: int | None = None
    team_id: int | None = None
    team_code: str | None = None
    author_email: str | None = None
    title: str | None = None
    category: str
    description: str
    observed_at: datetime
    notes: str | None = None
    review_status: str
    admin_feedback: str | None = None
    created_at: datetime


class AdminCitizenReportOut(BaseModel):
    id: int
    incident_id: int | None = None
    incident_code: str | None = None
    user_email: str | None = None
    category: str
    confirms_fire: bool
    note: str | None = None
    reporter_lat: float | None = None
    reporter_lon: float | None = None
    review_status: str
    admin_feedback: str | None = None
    created_at: datetime


class CreatePublicWarningRequest(BaseModel):
    incident_id: int | None = None
    title: str = Field(min_length=3, max_length=255)
    area_summary: str = Field(min_length=2, max_length=255)
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] = "HIGH"
    public_message: str = Field(min_length=5)
    safety_instructions: str = Field(min_length=5)
    expires_at: datetime | None = None
    danger_geometry: dict[str, Any] | None = None


class UpdatePublicWarningRequest(BaseModel):
    title: str | None = Field(default=None, min_length=3, max_length=255)
    area_summary: str | None = Field(default=None, min_length=2, max_length=255)
    severity: Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"] | None = None
    public_message: str | None = None
    safety_instructions: str | None = None
    expires_at: datetime | None = None


class PublicWarningOut(BaseModel):
    id: int
    incident_id: int | None = None
    title: str
    area_summary: str
    severity: str
    public_message: str
    safety_instructions: str
    danger_geometry: dict[str, Any] | None = None
    status: str
    effective_status: str = "ACTIVE"
    publishing_authority: str = "Civil Protection Command"
    published_at: datetime | None = None
    expires_at: datetime | None = None
    updated_at: datetime


class PublicCitizenReportRequest(BaseModel):
    category: str = Field(default="SMOKE_PLUME", max_length=64)
    note: str = Field(min_length=4, max_length=1000)
    region: str | None = Field(default=None, max_length=128)
    location_label: str | None = Field(default=None, max_length=255)
    observed_at: datetime | None = None
    contact_info: str | None = Field(default=None, max_length=128)
    attachment_name: str | None = Field(default=None, max_length=255)
    attachment_data: str | None = None
    reporter_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    reporter_lon: float | None = Field(default=None, ge=-180.0, le=180.0)


class PublicCitizenReportUpdateRequest(BaseModel):
    category: str | None = Field(default=None, max_length=64)
    note: str | None = Field(default=None, min_length=4, max_length=1000)
    region: str | None = Field(default=None, max_length=128)
    location_label: str | None = Field(default=None, max_length=255)
    observed_at: datetime | None = None
    contact_info: str | None = Field(default=None, max_length=128)
    reporter_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    reporter_lon: float | None = Field(default=None, ge=-180.0, le=180.0)


class CitizenReportHistoryEntry(BaseModel):
    status: str
    timestamp: str
    note: str | None = None


class PublicCitizenReportOut(BaseModel):
    id: int
    reference: str
    category: str
    note: str | None = None
    region: str | None = None
    location_label: str | None = None
    observed_at: datetime | None = None
    contact_info: str | None = None
    attachment_name: str | None = None
    attachment_data: str | None = None
    reporter_lat: float | None = None
    reporter_lon: float | None = None
    review_status: str
    admin_feedback: str | None = None
    reviewed_at: datetime | None = None
    updated_at: datetime | None = None
    related_incident_ref: str | None = None
    review_history: list[CitizenReportHistoryEntry] = Field(default_factory=list)
    created_at: datetime


class NotificationOut(BaseModel):
    id: int
    target_role: str
    incident_id: int | None = None
    category: str
    title: str
    message: str
    severity: str
    is_read: bool
    created_at: datetime


class TeamDroneAlertOut(BaseModel):
    id: int
    incident_id: int
    incident_code: str
    severity: str
    message: str
    advisory_summary: str | None = None
    review_status: str = "REVIEWED"
    suppressed_count: int = 0
    created_at: datetime
    acknowledged: bool
    acknowledged_at: datetime | None = None
    simulated: bool = True


class AuditLogOut(BaseModel):
    id: int
    user_email: str
    action: str
    resource_type: str
    resource_id: str | None = None
    previous_state: dict[str, Any] | None = None
    new_state: dict[str, Any] | None = None
    result: str
    details: dict[str, Any]
    created_at: datetime


class DeviceLocationCookie(BaseModel):
    lat: float
    lon: float
    radius_km: float = 50.0
    source: str = "GPS"
    updated_at: str | None = None


class SearchAreaCookie(BaseModel):
    label: str = ""
    lat: float | None = None
    lon: float | None = None
    radius_km: float = 50.0
    updated_at: str | None = None


class AlertCookiesRequest(BaseModel):
    device_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    device_lon: float | None = Field(default=None, ge=-180.0, le=180.0)
    device_radius_km: float = Field(default=50.0, ge=5.0, le=500.0)
    device_source: Literal["GPS", "MANUAL"] = "GPS"
    search_label: str | None = Field(default=None, max_length=120)
    search_lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    search_lon: float | None = Field(default=None, ge=-180.0, le=180.0)
    search_radius_km: float = Field(default=50.0, ge=5.0, le=500.0)


class MatchedPublicWarningOut(BaseModel):
    warning: PublicWarningOut
    match_reason: Literal["DEVICE_LOCATION", "SEARCH_AREA"]
    distance_km: float | None = None


class PublicMatchedAlertsOut(BaseModel):
    device_cookie: DeviceLocationCookie | None = None
    search_area_cookie: SearchAreaCookie | None = None
    total_published_warnings: int
    device_alerts: list[MatchedPublicWarningOut]
    search_area_alerts: list[MatchedPublicWarningOut]


class PublicAssociatedWarningOut(BaseModel):
    id: int
    title: str
    severity: str
    safety_instructions: str
    published_at: datetime | None = None


class PublicIncidentOut(BaseModel):
    id: int
    reference: str
    name: str
    region: str
    classification: str
    severity: str
    status: str
    estimated_area_km2: float | None = None
    boundary_status: str
    geometry: dict[str, Any] | None = None
    centroid_lat: float
    centroid_lon: float
    first_published_at: datetime
    latest_updated_at: datetime
    public_response_summary: str | None = None
    associated_warnings: list[PublicAssociatedWarningOut] = Field(default_factory=list)
    safety_instructions: list[str] = Field(default_factory=list)


class RegionalActivityPointOut(BaseModel):
    date: str
    confirmed_incidents: int


class PublicDashboardSummaryOut(BaseModel):
    selected_region: str | None = None
    published_incidents_count: int
    active_warnings_count: int
    my_reports_total: int
    my_reports_pending: int
    latest_updated_at: datetime | None = None
    available_regions: list[str] = Field(default_factory=list)
    regional_activity: list[RegionalActivityPointOut] = Field(default_factory=list)
