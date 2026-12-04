"""
Pruebas del sistema Hotel Ríos del Sur (pytest + pytest-django).

Identificadores PT-xx: pruebas de funcionamiento esperado.
Identificadores H-xx: pruebas marcadas "hallazgo"; detectan debilidades
conocidas y deben FALLAR antes de la corrección y PASAR después.
"""
from datetime import timedelta
from decimal import Decimal

import pytest
from django.conf import settings
from django.contrib.auth.models import User
from django.core.exceptions import ValidationError
from django.urls import reverse
from django.utils import timezone

from .forms import HabitacionForm, HuespedForm, RegistroClienteForm
from .models import Cliente, Habitacion, Huesped, Reserva

pytestmark = pytest.mark.django_db

CLAVE = 'Clave-Segura-123'


# ---------------------------------------------------------------- fixtures
@pytest.fixture
def hoy():
    return timezone.localdate()


@pytest.fixture
def habitacion():
    return Habitacion.objects.create(
        numero=101, tipo='doble', capacidad=2,
        precio=Decimal('50000'), estado='habilitada',
    )


def _crear_cliente(username, rut):
    usuario = User.objects.create_user(
        username=username, password=CLAVE, first_name='Nombre',
        last_name='Apellido', email=f'{username}@test.cl',
    )
    return Cliente.objects.create(usuario=usuario, rut=rut, telefono='+56911111111')


@pytest.fixture
def cliente_a():
    return _crear_cliente('cliente_a', '11111111-1')


@pytest.fixture
def cliente_b():
    return _crear_cliente('cliente_b', '22222222-2')


@pytest.fixture
def huesped():
    return Huesped.objects.create(
        nombre='Ana', apellido='Rojas', rut='33333333-3',
        telefono='+56922222222', correo='ana@test.cl',
    )


@pytest.fixture
def staff_client(client):
    usuario = User.objects.create_user('staff_t', password=CLAVE, is_staff=True)
    client.force_login(usuario)
    return client


def _reserva(cliente, huesped, habitacion, entrada, salida, estado='pendiente'):
    noches = (salida - entrada).days
    return Reserva.objects.create(
        cliente=cliente, huesped=huesped, habitacion=habitacion,
        fecha_entrada=entrada, fecha_salida=salida, estado=estado,
        cantidad_noches=noches, precio_total=habitacion.precio * noches,
    )


def _datos_habitacion(**extra):
    datos = {'numero': 201, 'tipo': 'doble', 'capacidad': 2,
             'precio': '45000', 'estado': 'habilitada', 'imagen': ''}
    datos.update(extra)
    return datos


def _datos_registro(**extra):
    datos = {'username': 'nuevo', 'first_name': 'Nuevo', 'last_name': 'Usuario',
             'email': 'nuevo@test.cl', 'rut': '44444444-4',
             'telefono': '+56933333333', 'password1': CLAVE, 'password2': CLAVE}
    datos.update(extra)
    return datos


# ------------------------------------------------- Pruebas unitarias (modelo)
def test_pt01_calculo_de_noches_y_precio(habitacion, hoy):
    reserva = Reserva(habitacion=habitacion, fecha_entrada=hoy,
                      fecha_salida=hoy + timedelta(days=3))
    reserva.calcular_precio()
    assert reserva.cantidad_noches == 3
    assert reserva.precio_total == Decimal('150000')


def test_pt02_fechas_invertidas_son_rechazadas(habitacion, hoy):
    reserva = Reserva(habitacion=habitacion, fecha_entrada=hoy + timedelta(days=5),
                      fecha_salida=hoy + timedelta(days=2), estado='pendiente')
    with pytest.raises(ValidationError):
        reserva.clean()


def test_pt03_reserva_superpuesta_es_rechazada(habitacion, cliente_a, huesped, hoy):
    entrada, salida = hoy + timedelta(days=10), hoy + timedelta(days=14)
    _reserva(cliente_a, huesped, habitacion, entrada, salida, 'confirmada')
    nueva = Reserva(habitacion=habitacion, fecha_entrada=entrada + timedelta(days=1),
                    fecha_salida=salida + timedelta(days=1), estado='pendiente')
    with pytest.raises(ValidationError):
        nueva.clean()


def test_pt04_habitacion_fuera_de_servicio_no_se_reserva(hoy):
    fuera = Habitacion.objects.create(numero=102, tipo='individual', capacidad=1,
                                      precio=Decimal('30000'), estado='fuera_servicio')
    reserva = Reserva(habitacion=fuera, fecha_entrada=hoy + timedelta(days=1),
                      fecha_salida=hoy + timedelta(days=2), estado='pendiente')
    with pytest.raises(ValidationError):
        reserva.clean()


# ------------------------------------------------ Pruebas de validación (forms)
def test_pt05_habitacion_valida_es_aceptada():
    assert HabitacionForm(data=_datos_habitacion()).is_valid()


@pytest.mark.parametrize('campo,valor', [('precio', '0'), ('precio', '-5'), ('capacidad', '0')])
def test_pt06_habitacion_rechaza_valores_no_positivos(campo, valor):
    form = HabitacionForm(data=_datos_habitacion(**{campo: valor}))
    assert not form.is_valid()
    assert campo in form.errors


def test_pt07_tipo_de_habitacion_fuera_de_la_lista_es_rechazado():
    form = HabitacionForm(data=_datos_habitacion(tipo='22'))
    assert not form.is_valid()
    assert 'tipo' in form.errors


def test_pt08_huesped_con_rut_repetido_es_rechazado(huesped):
    form = HuespedForm(data={'nombre': 'Otro', 'apellido': 'Nombre', 'rut': huesped.rut,
                             'telefono': '+56900000000', 'correo': 'otro@test.cl'})
    assert not form.is_valid()
    assert 'rut' in form.errors


def test_pt09_registro_rechaza_contrasena_debil():
    form = RegistroClienteForm(data=_datos_registro(password1='12345678', password2='12345678'))
    assert not form.is_valid()
    assert 'password2' in form.errors


def test_pt10_registro_rechaza_rut_ya_registrado(cliente_a):
    form = RegistroClienteForm(data=_datos_registro(rut=cliente_a.rut))
    assert not form.is_valid()
    assert 'rut' in form.errors


# --------------------------------------------- Pruebas de integración (vistas)
def test_pt11_disponibilidad_excluye_habitaciones_ocupadas(client, habitacion, cliente_a, huesped, hoy):
    entrada, salida = hoy + timedelta(days=10), hoy + timedelta(days=13)
    _reserva(cliente_a, huesped, habitacion, entrada, salida, 'confirmada')
    respuesta = client.get(reverse('lista_habitaciones'),
                           {'fecha_entrada': entrada.isoformat(), 'fecha_salida': salida.isoformat()})
    assert respuesta.status_code == 200
    assert habitacion not in respuesta.context['habitaciones']


def test_pt12_cliente_crea_reserva_pendiente_con_precio(client, habitacion, cliente_a, hoy):
    client.force_login(cliente_a.usuario)
    entrada, salida = hoy + timedelta(days=7), hoy + timedelta(days=9)
    respuesta = client.post(reverse('reservar_habitacion', args=[habitacion.id]),
                            {'fecha_entrada': entrada.isoformat(), 'fecha_salida': salida.isoformat()})
    assert respuesta.status_code == 302
    reserva = Reserva.objects.get()
    assert reserva.estado == 'pendiente'
    assert reserva.precio_total == Decimal('100000')


def test_pt13_admin_no_puede_crear_reserva_superpuesta(staff_client, habitacion, cliente_a, huesped, hoy):
    entrada, salida = hoy + timedelta(days=10), hoy + timedelta(days=13)
    _reserva(cliente_a, huesped, habitacion, entrada, salida, 'confirmada')
    respuesta = staff_client.post(reverse('crear_reserva'), {
        'cliente': cliente_a.id, 'huesped': huesped.id, 'habitacion': habitacion.id,
        'fecha_entrada': entrada.isoformat(), 'fecha_salida': salida.isoformat()})
    assert respuesta.status_code == 200
    assert Reserva.objects.count() == 1


def test_pt14_admin_confirma_reserva_pendiente(staff_client, habitacion, cliente_a, huesped, hoy):
    reserva = _reserva(cliente_a, huesped, habitacion, hoy + timedelta(days=5), hoy + timedelta(days=7))
    staff_client.post(reverse('confirmar_reserva', args=[reserva.id]))
    reserva.refresh_from_db()
    assert reserva.estado == 'confirmada'


def test_pt15_admin_cancela_reserva_confirmada(staff_client, habitacion, cliente_a, huesped, hoy):
    reserva = _reserva(cliente_a, huesped, habitacion, hoy + timedelta(days=5),
                       hoy + timedelta(days=7), 'confirmada')
    staff_client.post(reverse('cancelar_reserva', args=[reserva.id]))
    reserva.refresh_from_db()
    assert reserva.estado == 'cancelada'


def test_pt16_cancelar_por_get_no_modifica_la_reserva(staff_client, habitacion, cliente_a, huesped, hoy):
    reserva = _reserva(cliente_a, huesped, habitacion, hoy + timedelta(days=5), hoy + timedelta(days=7))
    respuesta = staff_client.get(reverse('cancelar_reserva', args=[reserva.id]))
    reserva.refresh_from_db()
    assert respuesta.status_code == 302
    assert reserva.estado == 'pendiente'


def test_pt17_cliente_cancela_su_reserva_futura(client, habitacion, cliente_a, huesped, hoy):
    reserva = _reserva(cliente_a, huesped, habitacion, hoy + timedelta(days=5), hoy + timedelta(days=7))
    client.force_login(cliente_a.usuario)
    client.post(reverse('cancelar_reserva_cliente', args=[reserva.id]))
    reserva.refresh_from_db()
    assert reserva.estado == 'cancelada'


def test_pt18_cliente_no_cancela_el_dia_de_entrada(client, habitacion, cliente_a, huesped, hoy):
    reserva = _reserva(cliente_a, huesped, habitacion, hoy, hoy + timedelta(days=2))
    client.force_login(cliente_a.usuario)
    client.post(reverse('cancelar_reserva_cliente', args=[reserva.id]))
    reserva.refresh_from_db()
    assert reserva.estado == 'pendiente'


def test_pt19_checkin_antes_de_la_fecha_es_rechazado(staff_client, habitacion, cliente_a, huesped, hoy):
    reserva = _reserva(cliente_a, huesped, habitacion, hoy + timedelta(days=1),
                       hoy + timedelta(days=3), 'confirmada')
    staff_client.post(reverse('realizar_checkin', args=[reserva.id]))
    reserva.refresh_from_db()
    assert reserva.estado == 'confirmada'


def test_pt20_checkin_en_fecha_registra_estadia(staff_client, habitacion, cliente_a, huesped, hoy):
    reserva = _reserva(cliente_a, huesped, habitacion, hoy, hoy + timedelta(days=2), 'confirmada')
    staff_client.post(reverse('realizar_checkin', args=[reserva.id]))
    reserva.refresh_from_db()
    assert reserva.estado == 'en_estadia'
    assert reserva.fecha_checkin is not None


def test_pt21_checkout_antes_de_la_salida_es_rechazado(staff_client, habitacion, cliente_a, huesped, hoy):
    reserva = _reserva(cliente_a, huesped, habitacion, hoy - timedelta(days=1),
                       hoy + timedelta(days=1), 'en_estadia')
    staff_client.post(reverse('realizar_checkout', args=[reserva.id]))
    reserva.refresh_from_db()
    assert reserva.estado == 'en_estadia'


def test_pt22_checkout_en_fecha_finaliza_la_estadia(staff_client, habitacion, cliente_a, huesped, hoy):
    reserva = _reserva(cliente_a, huesped, habitacion, hoy - timedelta(days=2), hoy, 'en_estadia')
    staff_client.post(reverse('realizar_checkout', args=[reserva.id]))
    reserva.refresh_from_db()
    assert reserva.estado == 'finalizada'
    assert reserva.fecha_checkout is not None


# ---------------------------------------------------- Pruebas de seguridad
def test_pt23_panel_sin_sesion_redirige_al_login(client):
    respuesta = client.get(reverse('dashboard'))
    assert respuesta.status_code == 302
    assert 'login' in respuesta.url


def test_pt24_panel_con_cuenta_de_cliente_es_rechazado(client, cliente_a):
    client.force_login(cliente_a.usuario)
    respuesta = client.get(reverse('dashboard'))
    assert respuesta.status_code == 302
    assert 'login' in respuesta.url


def test_pt25_administrador_accede_al_panel(staff_client):
    assert staff_client.get(reverse('dashboard')).status_code == 200


def test_pt26_cliente_no_cancela_reserva_ajena(client, habitacion, cliente_a, cliente_b, huesped, hoy):
    reserva = _reserva(cliente_a, huesped, habitacion, hoy + timedelta(days=5), hoy + timedelta(days=7))
    client.force_login(cliente_b.usuario)
    respuesta = client.post(reverse('cancelar_reserva_cliente', args=[reserva.id]))
    reserva.refresh_from_db()
    assert respuesta.status_code == 404
    assert reserva.estado == 'pendiente'


def test_pt27_cierre_de_sesion_solo_por_post(client, cliente_a):
    client.force_login(cliente_a.usuario)
    assert client.get(reverse('cerrar_sesion')).status_code == 405
    assert client.post(reverse('cerrar_sesion')).status_code == 302


def test_pt28_login_de_administrador_lleva_al_panel(client):
    User.objects.create_user('admin_l', password=CLAVE, is_staff=True)
    respuesta = client.post(reverse('iniciar_sesion'), {'username': 'admin_l', 'password': CLAVE})
    assert respuesta.status_code == 302
    assert respuesta.url == reverse('dashboard')


# ------------------------------- Pruebas que detectan hallazgos (antes: FALLAN)
@pytest.mark.hallazgo
@pytest.mark.parametrize('rut', ['abc', '12345678-0'])
def test_h01_huesped_rechaza_rut_chileno_invalido(rut):
    form = HuespedForm(data={'nombre': 'A', 'apellido': 'B', 'rut': rut,
                             'telefono': '+56911111111', 'correo': 'a@test.cl'})
    assert not form.is_valid()
    assert 'rut' in form.errors


@pytest.mark.hallazgo
@pytest.mark.parametrize('rut', ['abc', '12345678-0'])
def test_h01b_registro_rechaza_rut_chileno_invalido(rut):
    form = RegistroClienteForm(data=_datos_registro(rut=rut))
    assert not form.is_valid()
    assert 'rut' in form.errors


@pytest.mark.hallazgo
def test_h02_zona_horaria_corresponde_a_chile():
    assert settings.TIME_ZONE == 'America/Santiago'


# ------------------------------- Hallazgos de herramientas (H-03, H-04)
@pytest.mark.hallazgo
def test_h03_django_sin_vulnerabilidades_conocidas():
    import django
    assert django.VERSION >= (5, 2, 17)


@pytest.mark.hallazgo
def test_h04_configuracion_de_produccion_sin_advertencias():
    import os
    import subprocess
    import sys
    entorno = dict(
        os.environ,
        DJANGO_DEBUG='False',
        DJANGO_ALLOWED_HOSTS='hotel.example.cl',
        DJANGO_SECRET_KEY='prueba-' + 'aB3xY7kQ' * 6,
    )
    resultado = subprocess.run(
        [sys.executable, 'manage.py', 'check', '--deploy', '--fail-level', 'WARNING'],
        cwd=settings.BASE_DIR, env=entorno, capture_output=True, text=True,
    )
    assert resultado.returncode == 0, resultado.stderr
