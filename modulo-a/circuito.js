class Circuito {
  constructor(umbral, pausaMs, reloj = Date.now) {
    this.umbral = umbral;
    this.pausaMs = pausaMs;
    this.reloj = reloj;
    this.estado = 'CLOSED';
    this.fallos = 0;
    this.generacion = 0;
  }

  async ejecutar(operacion) {
    if (this.estado === 'OPEN' && this.reloj() >= this.reabrirEn) {
      this.estado = 'HALF_OPEN';
    } else if (this.estado !== 'CLOSED') {
      throw new Error('Circuito abierto');
    }
    const generacion = this.generacion;
    const prueba = this.estado === 'HALF_OPEN';
    let fallo = true;
    try {
      const respuesta = await operacion(prueba);
      fallo = respuesta.status >= 500;
      return respuesta;
    } finally {
      // Una respuesta tardía de una generación anterior no cambia el circuito.
      if (generacion === this.generacion) {
        this.fallos = fallo ? this.fallos + 1 : 0;
        if (fallo && (prueba || this.fallos >= this.umbral)) {
          this.estado = 'OPEN';
          this.reabrirEn = this.reloj() + this.pausaMs;
          this.generacion++;
        } else if (prueba) {
          this.estado = 'CLOSED';
          this.generacion++;
        }
      }
    }
  }
}

module.exports = Circuito;
