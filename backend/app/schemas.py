"""
Request/response models. Validation happens here before any file is written.
"""

from typing import Any, List, Literal, Optional

from pydantic import BaseModel, Field, model_validator


SWEEP_MODES = ("sweep_depth", "sweep_bearing")


class SweepSpec(BaseModel):
    """The swept quantity's range: source depth in metres, or bearing in degrees."""
    min: float
    max: float
    count: int = Field(10, ge=2, le=50, description="Number of values in the sweep")


class ScenarioParams(BaseModel):
    lat: float = Field(..., ge=-90, le=90, description="Source latitude, degrees")
    lon: float = Field(..., ge=-180, le=180, description="Source longitude, degrees")
    bearing: float = Field(..., ge=0, le=360, description="Compass bearing, degrees")

    frequency: int = Field(7500, gt=0, description="Hz")
    source_depth: int = Field(200, ge=0, description="metres")
    receiver_depth: int = Field(200, ge=0, description="metres")
    source_level: int = Field(135, description="dB")
    ambient_level: int = Field(70, description="dB")
    range_m: int = Field(5000, gt=0, description="Ray length in metres")
    # Only changes how the plots show range; range_m above is always metres.
    range_unit: Literal["m", "nmi"] = Field("m", description="Plot range unit: metres or nautical miles")

    mode: Literal["standard", "ranges", "depths", "sweep_depth", "sweep_bearing"] = "standard"
    # "bellhop" = Porter's original Fortran BELLHOP; "fast" = bellhopcxx, its C++ port.
    engine: Literal["bellhop", "fast"] = "bellhop"

    # Required by the sweep modes; its limits depend on the mode (see _check_sweep).
    sweep: Optional[SweepSpec] = None

    use_current_ssp: bool = False
    ssp_date: Optional[str] = Field("20230619", description="yyyymmdd")

    depth_data: Optional[List[float]] = Field(
        default_factory=list, description="Manual SSP override: depths in metres"
    )
    temperature_data: Optional[List[float]] = Field(
        default_factory=list, description="Manual SSP override: temperature in °C, same length as depth_data"
    )

    @model_validator(mode="after")
    def _check_ssp(self):
        if not self.use_current_ssp and not (self.depth_data and self.temperature_data):
            if not self.ssp_date or len(self.ssp_date) != 8 or not self.ssp_date.isdigit():
                raise ValueError("ssp_date must be 8 digits in yyyymmdd form.")

        if self.depth_data and any(
            b <= a for a, b in zip(self.depth_data, self.depth_data[1:])
        ):
            # Bellhop rejects a non-increasing SSP with a raw crash dump; catch
            # it here so the error is legible instead.
            raise ValueError("depth_data must be strictly increasing.")

        return self

    @model_validator(mode="after")
    def _check_sweep(self):
        if self.mode not in SWEEP_MODES:
            return self
        if self.sweep is None:
            raise ValueError(f"sweep is required when mode is {self.mode}.")

        low, high = self.sweep.min, self.sweep.max
        if self.mode == "sweep_depth":
            # A source at exactly 0 m is cancelled by the pressure-release
            # surface, so Bellhop returns no field for it.
            if low <= 0:
                raise ValueError("The shallowest sweep depth must be greater than 0 m.")
            if high <= low:
                raise ValueError("The deepest sweep depth must be greater than the shallowest.")
        else:
            if not (0 <= low <= 360 and 0 <= high <= 360):
                raise ValueError("Sweep bearings must be between 0 and 360 degrees.")
            if low == high:
                raise ValueError("The first and last sweep bearings must differ.")

        return self


class Figure(BaseModel):
    title: str
    image: str


class SweepFrame(BaseModel):
    """One value of a sweep: its TL heatmap and TL-versus-range slice."""
    value: float
    tl: Figure
    tl_slice: Figure


class RunResponse(BaseModel):
    mode: str
    ssp_file: str
    plots: List[Figure]
    diagnostics: Any = None
    notes: List[str] = []
    warnings: List[str] = []
    receiver_spacing_m: Optional[float] = None
    sweep_frames: List[SweepFrame] = []
    # What the frames step through, e.g. "Source depth", "m".
    sweep_axis: Optional[str] = None
    sweep_unit: Optional[str] = None


class ArrayPreset(BaseModel):
    name: str
    lat: float
    lon: float
