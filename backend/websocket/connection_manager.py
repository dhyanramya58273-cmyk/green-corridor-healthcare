"""Authenticated Real-Time WebSocket Connection Manager — Green Corridor (Healthcare)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any, Dict, Optional, Set, Tuple
from fastapi import WebSocket

from ..models.enums import UserRole, WsEventType
from ..models.schemas import AuthUserOut


class RealtimeConnectionManager:
    """
    Single-process WebSocket manager with strict driver & officer isolation:
    - Never accepts access tokens in URL query parameters.
    - Driver sockets are keyed by (driver_id, ambulance_id) so a driver receives
      ONLY events belonging to their own identity and assigned ambulance.
    - Officer sockets are keyed by organization_id.
    """

    def __init__(self) -> None:
        self._officer_sockets: Dict[str, Set[WebSocket]] = {}
        self._driver_sockets: Dict[Tuple[str, str], Set[WebSocket]] = {}
        self._hospital_sockets: Dict[str, Set[WebSocket]] = {}

    async def register_authenticated(self, ws: WebSocket, user: AuthUserOut) -> None:
        if user.role == UserRole.OFFICER:
            self._officer_sockets.setdefault(user.organization_id, set()).add(ws)
        elif user.role == UserRole.DRIVER and user.assigned_ambulance_id:
            key = (user.id, user.assigned_ambulance_id)
            self._driver_sockets.setdefault(key, set()).add(ws)
        elif user.role == UserRole.HOSPITAL_STAFF and user.assigned_hospital_id:
            self._hospital_sockets.setdefault(user.assigned_hospital_id, set()).add(ws)

    def disconnect(self, ws: WebSocket, user: Optional[AuthUserOut]) -> None:
        if not user:
            return
        if user.role == UserRole.OFFICER:
            peers = self._officer_sockets.get(user.organization_id)
            if peers:
                peers.discard(ws)
        elif user.role == UserRole.DRIVER and user.assigned_ambulance_id:
            key = (user.id, user.assigned_ambulance_id)
            peers = self._driver_sockets.get(key)
            if peers:
                peers.discard(ws)
        elif user.role == UserRole.HOSPITAL_STAFF and user.assigned_hospital_id:
            peers = self._hospital_sockets.get(user.assigned_hospital_id)
            if peers:
                peers.discard(ws)

    async def broadcast_event(
        self,
        event_type: WsEventType,
        organization_id: str,
        ambulance_id: str,
        mission_id: Optional[str],
        revision: int,
        payload: Dict[str, Any],
        driver_id: Optional[str] = None,
        mission_stage: Optional[str] = None,
        emergency_priority: Optional[str] = None,
        hospital_id: Optional[str] = None,
        previous_hospital_id: Optional[str] = None,
    ) -> None:
        eff_stage = mission_stage or payload.get("mission_stage")
        message = json.dumps(
            {
                "event_type": event_type.value,
                "ambulance_id": ambulance_id,
                "mission_id": mission_id,
                "mission_stage": eff_stage,
                "emergency_priority": emergency_priority or payload.get("emergency_priority"),
                "revision": revision,
                "event_timestamp": datetime.now(timezone.utc).isoformat(),
                "payload": payload,
            },
            default=str,
        )

        # Send to authorized officers in the organization
        officers = list(self._officer_sockets.get(organization_id, set()))
        for ws in officers:
            try:
                await ws.send_text(message)
            except Exception:
                self._officer_sockets.get(organization_id, set()).discard(ws)

        # Send ONLY to the matching authenticated driver + ambulance pair
        target_driver_id = driver_id or payload.get("driver_id")
        for (drv_id, amb_id), sockets in list(self._driver_sockets.items()):
            if amb_id != ambulance_id:
                continue
            if target_driver_id and drv_id != target_driver_id:
                continue
            for ws in list(sockets):
                try:
                    await ws.send_text(message)
                except Exception:
                    sockets.discard(ws)

        # Send ONLY to the committed destination hospital (never Stage 1 or other hospitals)
        target_hosp = hospital_id or payload.get("destination_hospital_id")
        if target_hosp and (
            eff_stage == "TRANSPORTING_PATIENT"
            or event_type in (
                WsEventType.MISSION_COMPLETED,
                WsEventType.MISSION_CANCELLED,
                WsEventType.HOSPITAL_INCOMING_UPDATED,
                WsEventType.HOSPITAL_ACK_UPDATED,
                WsEventType.HOSPITAL_HANDOVER_CONFIRMED,
            )
        ):
            for ws in list(self._hospital_sockets.get(target_hosp, set())):
                try:
                    await ws.send_text(message)
                except Exception:
                    self._hospital_sockets.get(target_hosp, set()).discard(ws)

        # If destination changed, notify previous hospital to withdraw incoming request
        if previous_hospital_id and previous_hospital_id != target_hosp:
            withdraw_msg = json.dumps(
                {
                    "event_type": WsEventType.HOSPITAL_INCOMING_UPDATED.value,
                    "ambulance_id": ambulance_id,
                    "mission_id": mission_id,
                    "mission_stage": eff_stage,
                    "revision": revision,
                    "event_timestamp": datetime.now(timezone.utc).isoformat(),
                    "payload": {
                        "mission_id": mission_id,
                        "ambulance_id": ambulance_id,
                        "withdrawn": True,
                        "hospital_id": previous_hospital_id,
                        "reason": "Ambulance destination changed",
                    },
                },
                default=str,
            )
            for ws in list(self._hospital_sockets.get(previous_hospital_id, set())):
                try:
                    await ws.send_text(withdraw_msg)
                except Exception:
                    self._hospital_sockets.get(previous_hospital_id, set()).discard(ws)

    async def broadcast_hospital_only(
        self,
        event_type: WsEventType,
        organization_id: str,
        hospital_id: str,
        payload: Dict[str, Any],
    ) -> None:
        message = json.dumps(
            {
                "event_type": event_type.value,
                "hospital_id": hospital_id,
                "event_timestamp": datetime.now(timezone.utc).isoformat(),
                "payload": payload,
            },
            default=str,
        )
        for ws in list(self._hospital_sockets.get(hospital_id, set())):
            try:
                await ws.send_text(message)
            except Exception:
                self._hospital_sockets.get(hospital_id, set()).discard(ws)
        for ws in list(self._officer_sockets.get(organization_id, set())):
            try:
                await ws.send_text(message)
            except Exception:
                self._officer_sockets.get(organization_id, set()).discard(ws)


ws_manager = RealtimeConnectionManager()
