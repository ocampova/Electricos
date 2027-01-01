/** Lo que hace falta saber para usar el programa, sin tecnicismos del programa. */
export function Ayuda({ equipo }: { equipo?: string }) {
  return (
    <main className="pagina angosta ayuda">
      <h1>Ayuda</h1>
      <nav aria-label="Temas">
        <a href="#casa" onClick={(e) => ir(e, "casa")}>Diseñar una casa</a>
        <a href="#edificio" onClick={(e) => ir(e, "edificio")}>Apartamentos</a>
        <a href="#archivos" onClick={(e) => ir(e, "archivos")}>Qué archivos sirven</a>
        <a href="#aprender" onClick={(e) => ir(e, "aprender")}>Enseñarle al programa</a>
        <a href="#problemas" onClick={(e) => ir(e, "problemas")}>Si algo sale mal</a>
      </nav>
      <section id="casa">
        <h2>Diseñar una casa</h2>
        <ol>
          <li><strong>Suba el plano arquitectónico</strong> en DWG o DXF, desde <a href="#/">Proyectos</a>.</li>
          <li><strong>Confirme los cuartos.</strong> El programa los encuentra solo. Usted revisa que los nombres y las medidas estén bien.</li>
          <li><strong>Revise la instalación.</strong> Tomacorrientes, luces, apagadores y circuitos ya vienen puestos. Arrastre lo que quiera mover, o escriba el cambio en «Pedir cambios».</li>
          <li><strong>Descargue el plano eléctrico.</strong> Es su mismo plano, con la instalación, los cuadros y el unifilar en capas nuevas. Ahí mismo sale la memoria de cálculo en Word.</li>
          <li><strong>Llene el cajetín</strong> con el propietario, la cédula y los datos del registro. Sale en todas las láminas.</li>
          <li><strong>Agregue la ubicación</strong> si el plano arquitectónico no la trae. Copie las coordenadas del mapa y calque las calles sobre una captura de pantalla.</li>
        </ol>
        <p className="suave">El resultado es un borrador: un ingeniero tiene que revisarlo y firmarlo.</p>
      </section>
      <section id="edificio">
        <h2>Un edificio de apartamentos</h2>
        <p>Sirve para edificios pequeños, de hasta 20 apartamentos, con servicio monofásico. Se sube igual que una casa: un solo plano con todo el edificio.</p>
        <ol>
          <li><strong>Revise de qué apartamento es cada cuarto.</strong> El programa lo deduce por las puertas y le da un color a cada uno. Los pasillos y las gradas quedan en «Áreas comunes».</li>
          <li><strong>Corrija un apartamento y cópielo.</strong> Los que son iguales reciben la misma instalación. Si cambia uno, use «Copiar a los iguales».</li>
          <li><strong>Ponga el medidor</strong> donde va el panel de medidores. De ahí salen los tableros TA, TB… y el TSC de las áreas comunes.</li>
        </ol>
        <p className="suave">La compañía eléctrica define el punto de entrega y si hace falta un transformador. El programa no hace servicios trifásicos, ascensores ni locales comerciales.</p>
      </section>
      <section id="archivos">
        <h2>Qué archivos sirven</h2>
        <p>Suba el plano original, en DWG o DXF. Los planos que entrega el programa son DXF y se abren en AutoCAD. No lee PDF.</p>
        <p>Si el archivo trae la misma casa dibujada varias veces, se diseña una sola y el plano sale sobre esa. Si son casas distintas, pida usarlas todas en «Cuartos».</p>
        <p>Si un DWG no se puede abrir, o la casa viene de otro archivo:</p>
        <ol>
          <li>Abra el plano en AutoCAD.</li>
          <li>Si la casa viene de otro archivo (referencia externa), escriba <kbd>XREF</kbd>, haga clic derecho sobre ella y elija <strong>Unir</strong> (Bind).</li>
          <li>Escriba <kbd>DXFOUT</kbd> y presione Enter.</li>
          <li>Elija el tipo «AutoCAD 2018 DXF» o uno anterior, y guarde.</li>
        </ol>
        <p>No es obligatorio, pero así lo lee mejor:</p>
        <ul>
          <li>Cada cuarto con su nombre escrito adentro.</li>
          <li>Muros, puertas y ventanas en capas separadas.</li>
          <li>Puertas, muebles y símbolos como bloques, sin explotar.</li>
        </ul>
      </section>
      <section id="aprender">
        <h2>Enseñarle al programa</h2>
        <p>
          Suba a la {equipo ? <a href={`#/equipo/${equipo}/conocimiento`}>base de conocimiento</a> : "base de conocimiento"} los planos eléctricos que ya hicieron: todos juntos, uno por casa. Con 3 casas
          empieza a notar sus costumbres y se las propone. Ustedes deciden cuáles adoptar.
        </p>
        <p>También aprende de cada proyecto que den por entregado.</p>
      </section>
      <section id="problemas">
        <h2>Si algo sale mal</h2>
        <dl>
          <div><dt>Faltan cuartos o salieron mal</dt><dd>Toque el cuarto para corregirlo, o use «Cuarto» en la barra del plano para dibujarlo.</dd></div>
          <div><dt>Las medidas no son correctas</dt><dd>En la revisión de los cuartos, toque «Corregir la medida» y marque en el plano algo que sepa cuánto mide.</dd></div>
          <div><dt>Corregí el plano en AutoCAD</dt><dd>En la página del proyecto, toque «Cambiar» junto al plano y suba el nuevo. Los cuartos se leen otra vez.</dd></div>
          <div><dt>Quiero empezar de nuevo o quitar una prueba</dt><dd>Abajo en la página del proyecto está «Reiniciar o eliminar el proyecto». Lo eliminado se puede recuperar al final de la lista de proyectos.</dd></div>
          <div><dt>Me equivoqué</dt><dd>«Deshacer» quita el último cambio. Nada se pierde: el plano que subió nunca se modifica.</dd></div>
          <div><dt>No puedo aprobar</dt><dd>Solo aprueba quien administra el equipo. Abajo del panel dice qué falta.</dd></div>
        </dl>
      </section>
    </main>
  );
}

// La dirección ya usa el # para las páginas, así que los temas se buscan a mano.
function ir(e: { preventDefault: () => void }, id: string) {
  e.preventDefault();
  document.getElementById(id)?.scrollIntoView({ behavior: "smooth" });
}
