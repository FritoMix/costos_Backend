"""
Contratos de entrada y salida del modulo Catalogos.
"""

from datetime import date, time
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

# --- Catalogos simples (solo nombre + activo) ------------------------------


class CatalogoSalida(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    activo: bool


class CatalogoGuardar(BaseModel):
    nombre: str = Field(min_length=1, max_length=100)
    activo: bool = True


class CategoriaSalida(CatalogoSalida):
    # Sabores permitidos (V23). Vacio: acepta todos los sabores activos.
    sabor_ids: list[int] = []
    # Materias primas asociadas (V36). Vacio: no restringe.
    materia_prima_ids: list[int] = []


class CategoriaGuardar(CatalogoGuardar):
    # None (cliente viejo que no lo envia): conserva los sabores que tenia.
    sabor_ids: list[int] | None = None
    # None (cliente viejo): conserva las materias primas que ya tenía.
    materia_prima_ids: list[int] | None = None


# --- Turnos ----------------------------------------------------------------


class TurnoSalida(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    hora_inicio: time
    hora_fin: time
    cruza_medianoche: bool
    activo: bool


class TurnoGuardar(BaseModel):
    nombre: str = Field(min_length=1, max_length=50)
    hora_inicio: time
    hora_fin: time
    activo: bool = True
    # No se pide al usuario: se deduce sola (si la hora de fin es menor
    # que la de inicio, el turno cruza la medianoche).


# --- Hornos ----------------------------------------------------------------


class TipoAceiteSalida(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    densidad_kg_por_litro: Decimal
    proveedor: str | None
    activo: bool
    # Categorías donde aplica. Vacío: no restringe (compatibilidad).
    categoria_ids: list[int] = []


class TipoAceiteGuardar(BaseModel):
    nombre: str = Field(min_length=1, max_length=100)
    densidad_kg_por_litro: Decimal = Field(gt=Decimal("0.5"), lt=Decimal("1.2"))
    proveedor: str | None = Field(default=None, max_length=150)
    activo: bool = True
    # None (cliente viejo): conserva las categorías que ya tenía.
    categoria_ids: list[int] | None = None


class LineaSalida(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    codigo: str
    nombre: str
    unidad_materia_prima: str
    nombre_materia_prima: str
    usa_bodega: bool
    pide_variedad: bool
    permite_canastillas: bool
    unidades_orden: list[str]
    activo: bool


class VariedadSalida(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    linea_id: int
    nombre: str
    activo: bool


class VariedadGuardar(BaseModel):
    linea_id: int
    nombre: str = Field(min_length=1, max_length=80)
    activo: bool = True


class HornoSalida(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre: str
    activo: bool
    tipo_aceite: str | None
    aceite: TipoAceiteSalida | None = None
    apto_exportacion: bool
    tanque_diametro_cm: Decimal | None
    litros_por_cm_manual: Decimal | None
    # Calculado: lo que la app realmente usa para convertir cm a litros.
    litros_por_cm: Decimal | None
    capacidad_bultos_hora: Decimal | None
    # Lineas sin Bodega (V28). Papa usa capacidad_bultos_hora.
    capacidad_kg_hora: Decimal | None = None
    # "continuo" o "batch" (V31).
    tipo: str = "continuo"
    categorias: list[CatalogoSalida]
    linea: LineaSalida | None = None


class HornoGuardar(BaseModel):
    nombre: str = Field(min_length=1, max_length=50)
    activo: bool = True
    tipo_aceite: str | None = Field(default=None, max_length=50)
    # Aceite del catalogo (V18). Un cliente viejo que no lo envia lo conserva.
    aceite_id: int | None = None
    # Linea del horno (V21). Si no se envia, conserva la suya (o papa si es nuevo).
    linea_id: int | None = None
    apto_exportacion: bool = False
    tanque_diametro_cm: Decimal | None = Field(default=None, ge=0)
    litros_por_cm_manual: Decimal | None = Field(default=None, ge=0)
    capacidad_bultos_hora: Decimal | None = Field(
        default=None, gt=0, le=Decimal("9999.99")
    )
    # Lineas sin Bodega (V28): kilos de materia prima por hora.
    capacidad_kg_hora: Decimal | None = Field(default=None, gt=0, le=Decimal("99999.99"))
    # Tipo de horno (V31). Un cliente viejo que no lo envia lo conserva.
    tipo: Literal["continuo", "batch"] = "continuo"
    categoria_ids: list[int] = Field(default_factory=list)

    @field_validator("capacidad_bultos_hora")
    @classmethod
    def _capacidad_entera(cls, valor: Decimal | None) -> Decimal | None:
        if valor is not None and valor != valor.to_integral_value():
            raise ValueError("La capacidad debe ser un número entero de bultos por hora.")
        return valor

    @field_validator("capacidad_kg_hora")
    @classmethod
    def _capacidad_kg_entera(cls, valor: Decimal | None) -> Decimal | None:
        if valor is not None and valor != valor.to_integral_value():
            raise ValueError("La capacidad debe ser un número entero de kilos por hora.")
        return valor


class HornoCapacidadGuardar(BaseModel):
    capacidad_bultos_hora: Decimal = Field(gt=0, le=Decimal("9999.99"))

    @field_validator("capacidad_bultos_hora")
    @classmethod
    def _capacidad_entera(cls, valor: Decimal) -> Decimal:
        if valor != valor.to_integral_value():
            raise ValueError("La capacidad debe ser un número entero de bultos por hora.")
        return valor


# --- Productos -------------------------------------------------------------


class ProductoSalida(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    nombre_comercial: str
    activo: bool
    peso_estandar_canastilla_kg: Decimal | None
    destino: str = "ambos"
    sabor_minimo_pct: Decimal | None = None
    sabor_maximo_pct: Decimal | None = None
    categoria: CatalogoSalida


class ProductoGuardar(BaseModel):
    nombre_comercial: str = Field(min_length=1, max_length=150)
    categoria_id: int
    activo: bool = True
    peso_estandar_canastilla_kg: Decimal | None = Field(default=None, gt=0)
    # Un cliente viejo que no lo envia conserva el destino actual.
    destino: Literal["nacional", "exportacion", "ambos"] = "ambos"
    # Rango de % de sabor esperado (V21). Vacio: sin control.
    sabor_minimo_pct: Decimal | None = Field(default=None, ge=0, le=100)
    sabor_maximo_pct: Decimal | None = Field(default=None, gt=0, le=100)

    @model_validator(mode="after")
    def _rango_sabor(self) -> "ProductoGuardar":
        if (
            self.sabor_minimo_pct is not None
            and self.sabor_maximo_pct is not None
            and self.sabor_minimo_pct > self.sabor_maximo_pct
        ):
            raise ValueError("El % mínimo de sabor no puede ser mayor que el máximo.")
        return self


# --- Configuracion de planta ----------------------------------------------


class ConfiguracionSalida(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    peso_estandar_bulto_kg: Decimal | None
    peso_estandar_canastilla_kg: Decimal | None


class ConfiguracionGuardar(BaseModel):
    peso_estandar_bulto_kg: Decimal | None = Field(default=None, gt=0)
    peso_estandar_canastilla_kg: Decimal | None = Field(default=None, gt=0)


# --- Densidad del aceite ---------------------------------------------------


class MuestraDensidadSalida(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    horno_id: int
    fecha: date
    densidad_kg_por_litro: Decimal


class MuestraDensidadCrear(BaseModel):
    horno_id: int
    fecha: date
    densidad_kg_por_litro: Decimal = Field(gt=0, le=2)


class DensidadVigenteSalida(BaseModel):
    """Ultima densidad conocida de un horno, para mostrarla en pantalla."""

    horno_id: int
    horno_nombre: str
    fecha: date | None
    densidad_kg_por_litro: Decimal | None


# --- Materias primas por categoría (V36) ------------------------------------


class MateriaPrimaSalida(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    codigo: str | None
    nombre: str
    activo: bool
    # Categorías que usan esta materia prima.
    categoria_ids: list[int] = []


class MateriaPrimaGuardar(BaseModel):
    codigo: str | None = Field(default=None, max_length=30)
    nombre: str = Field(min_length=1, max_length=100)
    activo: bool = True
    # None (cliente viejo): conserva las categorías actuales.
    categoria_ids: list[int] | None = None
