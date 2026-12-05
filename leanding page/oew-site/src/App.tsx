import { lazy, Suspense, useEffect, useRef, useState } from 'react'
import { Canvas, useFrame, useLoader } from '@react-three/fiber'
import { OrbitControls, Stars } from '@react-three/drei'
import { AnimatePresence, motion, useReducedMotion, useScroll, useTransform } from 'framer-motion'
import { ArrowDown, ArrowRight, Menu, X } from 'lucide-react'
import * as THREE from 'three'
import { OEW_APPLICATION_URL } from './config'

const navItems = [
  ['Home', 'home'], ['About', 'about'], ['Our Mission', 'mission'],
  ['Technology', 'technology'], ['How It Works', 'how-it-works'],
] as const

function Reveal({ children, className = '', delay = 0 }: { children: React.ReactNode; className?: string; delay?: number }) {
  const reduceMotion = useReducedMotion()
  return (
    <motion.div className={className}
      initial={reduceMotion ? false : { opacity: 0, y: 28 }}
      whileInView={reduceMotion ? undefined : { opacity: 1, y: 0 }}
      viewport={{ once: true, amount: 0.18 }}
      transition={{ duration: 0.8, delay, ease: [0.22, 1, 0.36, 1] }}>
      {children}
    </motion.div>
  )
}

function latLonToVector3(lat: number, lon: number, radius: number) {
  const phi=(90-lat)*(Math.PI/180), theta=(lon+180)*(Math.PI/180)
  return new THREE.Vector3(-(radius*Math.sin(phi)*Math.cos(theta)), radius*Math.cos(phi), radius*Math.sin(phi)*Math.sin(theta))
}

function ThermalPixel({lat, lon, frp}: {lat:number; lon:number; frp:number}) {
  const pos = latLonToVector3(lat, lon, 2.015)
  const normal = pos.clone().normalize()
  const quaternion = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 0, 1), normal)
  const size = 0.038 + Math.min(frp, 90) / 90 * 0.035
  const color = frp > 82 ? '#fff2b0'
    : frp > 58 ? '#fff06a'
    : frp > 34 ? '#ff9d32'
    : frp > 18 ? '#f04b20'
    : '#9f271b'
  return (
    <group position={pos} quaternion={quaternion}>
      <mesh>
        <planeGeometry args={[size * 1.45, size]} />
        <meshBasicMaterial color={color} transparent opacity={0.82 + frp / 500} blending={THREE.AdditiveBlending} depthWrite={false} toneMapped={false} />
      </mesh>
      <mesh position={[0, 0, -0.002]}>
        <planeGeometry args={[size * 3.2, size * 2.8]} />
        <meshBasicMaterial color={frp > 45 ? '#ff8a28' : '#d94b20'} transparent opacity={0.11} blending={THREE.AdditiveBlending} depthWrite={false} toneMapped={false} />
      </mesh>
    </group>
  )
}

function Globe({paused}:{paused:boolean}) {
  const group=useRef<THREE.Group>(null)
  const [earthMap, normalMap, specularMap, cloudsMap] = useLoader(THREE.TextureLoader, [
    '/earth/earth-atmos-2048.jpg',
    '/earth/earth-normal-2048.jpg',
    '/earth/earth-specular-2048.jpg',
    '/earth/earth-clouds-1024.png',
  ])
  ;[earthMap, normalMap, specularMap, cloudsMap].forEach((texture) => {
    texture.colorSpace = texture === earthMap ? THREE.SRGBColorSpace : THREE.NoColorSpace
    texture.anisotropy = 8
  })
  useFrame((_,delta)=>{if(group.current&&!paused)group.current.rotation.y+=delta*.06})
  const clusters = [
    { lat: 39.2, lon: -120.8, count: 28, spread: 2.8, seed: 3 },
    { lat: -11.1, lon: -55.6, count: 34, spread: 3.2, seed: 11 },
    { lat: 8.8, lon: 21.5, count: 26, spread: 3.6, seed: 17 },
    { lat: 42.2, lon: 27.8, count: 21, spread: 2.4, seed: 23 },
    { lat: 61.2, lon: 99.0, count: 31, spread: 4.2, seed: 29 },
    { lat: -31.6, lon: 145.2, count: 24, spread: 2.8, seed: 37 },
    { lat: 19.1, lon: 102.4, count: 29, spread: 3.0, seed: 43 },
    { lat: 35.1, lon: 135.2, count: 18, spread: 2.2, seed: 47 },
  ] as const

  const detections = clusters.flatMap((cluster) =>
    Array.from({ length: cluster.count }, (_, index) => {
      const xSeed = Math.sin((index + 1) * (cluster.seed + 1.71)) * 43758.5453
      const ySeed = Math.sin((index + 1) * (cluster.seed + 2.23)) * 24634.6345
      const xNoise = (xSeed - Math.floor(xSeed)) - 0.5
      const yNoise = (ySeed - Math.floor(ySeed)) - 0.5
      const distance = Math.sqrt(xNoise * xNoise + yNoise * yNoise)
      const shape = Math.max(0.12, 1 - distance * 0.9)
      const intensitySeed = Math.sin((index + 1) * (cluster.seed + 5.37)) * 1000
      const intensity = Math.round(8 + (intensitySeed - Math.floor(intensitySeed)) * 82 * shape)
      return [
        cluster.lat + yNoise * cluster.spread * (index % 5 === 0 ? 1.25 : 0.78),
        cluster.lon + xNoise * cluster.spread * (index % 3 === 0 ? 1.32 : 0.88),
        intensity,
      ] as const
    }),
  )
  return <group ref={group}>
    <mesh>
      <sphereGeometry args={[2,128,128]} />
      <meshStandardMaterial map={earthMap} normalMap={normalMap} roughnessMap={specularMap} roughness={0.82} metalness={0.02} />
    </mesh>
    <mesh scale={1.008}>
      <sphereGeometry args={[2,128,128]} />
      <meshPhongMaterial map={cloudsMap} transparent opacity={0.34} depthWrite={false} blending={THREE.NormalBlending} />
    </mesh>
    <mesh scale={1.018}>
      <sphereGeometry args={[2,96,96]} />
      <shaderMaterial
        transparent
        side={THREE.BackSide}
        depthWrite={false}
        blending={THREE.AdditiveBlending}
        uniforms={{ glowColor:{value:new THREE.Color('#65b6db')} }}
        vertexShader={`varying vec3 vNormal; void main(){ vNormal=normalize(normalMatrix*normal); gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0); }`}
        fragmentShader={`uniform vec3 glowColor; varying vec3 vNormal; void main(){ float intensity=pow(0.82-dot(vNormal,vec3(0.0,0.0,1.0)),3.0); gl_FragColor=vec4(glowColor,intensity*0.42); }`}
      />
    </mesh>
    {detections.map(([lat,lon,frp], index)=><ThermalPixel key={`${lat.toFixed(3)}-${lon.toFixed(3)}-${index}`} lat={lat} lon={lon} frp={frp}/>)}
  </group>
}

function EarthScene({paused}:{paused:boolean}) {
  const reduceMotion=useReducedMotion()
  return <Canvas camera={{position:[0,.15,6],fov:38}} dpr={[1,1.8]} gl={{antialias:true,alpha:true}} onCreated={({gl})=>gl.setClearColor('#02050a',0)}>
    <ambientLight intensity={.22}/><directionalLight position={[5,3,5]} intensity={3.2} color="#d8ebff"/><pointLight position={[-5,-2,3]} intensity={.32} color="#246aa8"/>
    <Stars radius={60} depth={20} count={reduceMotion?350:900} factor={2} saturation={0} fade/>
    <Globe paused={paused||Boolean(reduceMotion)}/><OrbitControls enablePan={false} enableZoom={false} rotateSpeed={.35}/>
  </Canvas>
}

function EarthFallback(){return <div className="earth-fallback" role="img" aria-label="Illustrative Earth from space"><div className="fallback-orbit"/></div>}

function EarthView({paused}:{paused:boolean}) {
  const [webgl,setWebgl]=useState(true)
  useEffect(()=>{try{const canvas=document.createElement('canvas');setWebgl(Boolean(canvas.getContext('webgl2')||canvas.getContext('webgl')))}catch{setWebgl(false)}},[])
  return webgl?<EarthScene paused={paused}/>:<EarthFallback/>
}

function Logo(){return <a className="logo" href="#home" aria-label="OEW home"><img className="logo-image" src="/branding/orbital-satellite-logo.png" alt="" /><span>OEW</span></a>}

function Nav(){
  const [open,setOpen]=useState(false)
  return <header className="nav-shell"><Logo/><nav className={open?'nav-links open':'nav-links'} aria-label="Primary navigation">
    {navItems.map(([label,id])=> <a key={id} href={`#${id}`} onClick={()=>setOpen(false)}>{label}</a>)}
    <a className="nav-cta" href={OEW_APPLICATION_URL} target="_top" onClick={()=>setOpen(false)}>Get Started <ArrowRight size={14}/></a>
  </nav><button className="menu-button" type="button" aria-label={open?'Close menu':'Open menu'} onClick={()=>setOpen(!open)}>{open?<X/>:<Menu/>}</button></header>
}

function SectionLabel({children}:{children:React.ReactNode}){return <div className="section-label"><span/> {children}</div>}

const NasaModelStage = lazy(() => import('./NasaModelStage'))

function CinematicPhoto({src, alt, className = ''}:{src:string;alt:string;className?:string}) {
  const ref = useRef<HTMLDivElement>(null)
  const reduceMotion = useReducedMotion()
  const { scrollYProgress } = useScroll({ target: ref, offset: ['start end', 'end start'] })
  const y = useTransform(scrollYProgress, [0, 1], reduceMotion ? [0, 0] : [34, -34])
  return <div ref={ref} className={`cinematic-photo ${className}`}>
    <motion.img src={src} alt={alt} loading="lazy" style={{ y }} />
  </div>
}

function EnvironmentalSection() {
  const [layer, setLayer] = useState<'land' | 'fire'>('land')
  const reduceMotion = useReducedMotion()
  const image = layer === 'land'
    ? {
      src: '/imagery/pennsylvania-forest-nasa.jpg',
      alt: 'Landsat view of Pennsylvania hills showing terrain and vegetation',
      credit: 'NASA Earth Observatory · Landsat 8 · Pennsylvania, 2020',
    }
    : {
      src: '/imagery/amazon-fire-nasa.jpg',
      alt: 'NASA satellite observation of smoke above rainforest and river',
      credit: 'NASA Earth Observatory · Aqua MODIS · Amazon, 12 Oct 2026',
    }
  return <section className="environment-story">
    <div className="environment-visual">
      <AnimatePresence mode="wait">
        <motion.img key={layer} src={image.src} alt={image.alt} loading="lazy"
          initial={{ opacity: 0, scale: reduceMotion ? 1 : 1.04 }} animate={{ opacity: 1, scale: 1 }}
          exit={{ opacity: 0 }} transition={{ duration: reduceMotion ? 0 : 0.9 }} />
      </AnimatePresence>
      <div className={layer === 'fire' ? 'environment-thermal' : 'environment-shade'} />
      <div className="environment-image-credit">{image.credit}</div>
    </div>
    <div className="environment-copy">
      <Reveal>
        <SectionLabel>Environmental analysis</SectionLabel>
        <h2>Read the landscape,<br /><em>not just the signal.</em></h2>
        <p>Terrain, vegetation, humidity, temperature, wind and protected areas help give an observation its geographic context. Historical observations show how that context changes over time.</p>
        <p className="estimate-note">Experimental spread assessments are simplified illustrative estimates, not validated predictions.</p>
      </Reveal>
      <div className="environment-controls" role="group" aria-label="Select satellite imagery layer">
        <button type="button" className={layer === 'land' ? 'active' : ''} aria-pressed={layer === 'land'} onClick={() => setLayer('land')}>Terrain & vegetation</button>
        <button type="button" className={layer === 'fire' ? 'active' : ''} aria-pressed={layer === 'fire'} onClick={() => setLayer('fire')}>Smoke & fire context</button>
      </div>
    </div>
  </section>
}

function App(){
  const [paused,setPaused]=useState(false)
  return <main>
    <Nav/>
    <section className="hero-section" id="home">
      <div className="hero-grid"/>
      <div className="hero-copy"><Reveal>
        <h1>A safer Earth starts with a <em>better view.</em></h1>
        <p className="hero-description">Observing our planet from above to better understand wildfire activity, protect ecosystems and support informed emergency coordination.</p>
      </Reveal></div>
      <div className="earth-wrap" onPointerEnter={()=>setPaused(true)} onPointerLeave={()=>setPaused(false)}><Suspense fallback={<EarthFallback/>}><EarthView paused={paused}/></Suspense></div>
      <a className="scroll-cue" href="#problem"><span>Discover the project</span><ArrowDown size={16}/></a>
    </section>

    <section className="challenge-story" id="problem">
      <Reveal className="challenge-copy">
        <SectionLabel>The challenge</SectionLabel>
        <h2>Every minute<br />matters.</h2>
        <p>Wildfires move through forests, communities and watersheds. Seeing a heat signal is only the beginning: it must be located, understood and reviewed in context.</p>
        <div className="challenge-notes"><span>Delayed observation</span><span>Vast, changing terrain</span><span>Signals need interpretation</span></div>
      </Reveal>
    </section>

    <section className="about-story" id="about">
      <CinematicPhoto src="/imagery/thermal-globe-illustrative.jpg" alt="Illustrative false-colour thermal globe visualization" className="about-visual" />
      <Reveal className="about-copy">
        <SectionLabel>About OEW</SectionLabel>
        <h2>A new perspective<br />from <em>above.</em></h2>
        <p>Orbital Earth Watch brings satellite thermal observations, geographic and environmental context, and simulated aerial reconnaissance into one understandable view.</p>
      </Reveal>
    </section>

    <section className="mission-story" id="mission">
      <CinematicPhoto src="/imagery/amazon-fire-nasa.jpg" alt="Smoke above rainforest in NASA's Aqua satellite observation of the Amazon" className="mission-landscape" />
      <div className="mission-shade" />
      <Reveal className="mission-heading"><SectionLabel>Our mission</SectionLabel><h2>Observe.<br />Understand.<br /><em>Protect.</em></h2></Reveal>
      <div className="mission-objectives">
        <Reveal><span>01 — Observe & review</span><p>Surface potential wildfire activity from thermal observations; review evidence before classifying it.</p></Reveal>
        <Reveal delay={0.08}><span>02 — Understand place</span><p>Follow observed activity over time and relate it to terrain, weather and protected areas.</p></Reveal>
        <Reveal delay={0.16}><span>03 — Share responsibly</span><p>Explore tools that can support authorized coordination and improve access to reviewed information.</p></Reveal>
        <Reveal delay={0.24}><span>04 — Explore new views</span><p>Demonstrate how simulated aerial reconnaissance may add local geographic context.</p></Reveal>
      </div>
      <div className="mission-credit">NASA Earth Observatory · Aqua MODIS · Amazon, 12 Oct 2026</div>
    </section>

    <section className="satellite-story" id="technology">
      <div className="satellite-copy">
        <Reveal>
          <SectionLabel>Satellite observations</SectionLabel>
          <h2>Seeing beyond<br /><em>visible light.</em></h2>
          <p>Earth-observing instruments can measure thermal infrared energy emitted by the surface. Unusually strong signatures may point to a fire, but can also come from industry and other heat sources.</p>
          <p>FRP describes observed radiative power — not temperature. Coordinates, source-reported confidence, timestamps and historical observations all matter when interpreting a detection.</p>
          <span className="sensor-note">The light-cone effect is an educational illustration; infrared is not visible to the human eye.</span>
        </Reveal>
      </div>
      <div className="satellite-stage">
        <Suspense fallback={<div className="model-loading">Loading NASA satellite model…</div>}>
          <NasaModelStage model="suomi-npp" />
        </Suspense>
        <div className="model-credit">NASA Suomi NPP spacecraft · official 3D model</div>
      </div>
    </section>

    <EnvironmentalSection />

    <section className="drone-story">
      <CinematicPhoto src="/imagery/pennsylvania-forest-nasa.jpg" alt="Satellite view across forested Pennsylvania terrain" className="drone-landscape" />
      <div className="drone-shade" />
      <div className="drone-stage">
        <Suspense fallback={<div className="model-loading">Loading NASA aerial model…</div>}>
          <NasaModelStage model="ingenuity" />
        </Suspense>
        <div className="model-credit">NASA Ingenuity Mars Helicopter · illustrative model</div>
      </div>
      <Reveal className="drone-copy">
        <SectionLabel>Simulated aerial reconnaissance</SectionLabel>
        <h2>From orbit to a<br /><em>closer perspective.</em></h2>
        <p>A broad satellite view and a closer aerial perspective answer different questions. In OEW, simulated reconnaissance explores how localized observations could add context to an incident assessment.</p>
      </Reveal>
    </section>

    <section className="process-story" id="how-it-works">
      <Reveal className="process-intro"><SectionLabel>How OEW works</SectionLabel><h2>Observation becomes<br /><em>understanding.</em></h2></Reveal>
      <div className="process-steps">
        {[
          ['01', 'Observe', 'Satellite instruments record thermal anomalies.'],
          ['02', 'Process', 'Observations are organized with geographic and environmental context.'],
          ['03', 'Review', 'Related detections are grouped as potential incidents for assessment.'],
          ['04', 'Inform', 'Reviewed information can reach authorized users and the public.'],
        ].map(([num, title, text], i) => <Reveal className="process-row" delay={i * 0.06} key={num}>
          <span>{num}</span><h3>{title}</h3><p>{text}</p>
        </Reveal>)}
      </div>
    </section>

    <section className="people-story">
      <Reveal className="people-heading"><SectionLabel>Who benefits</SectionLabel><h2>One view.<br /><em>Different responsibilities.</em></h2></Reveal>
      <div className="people-list">
        {[
          ['Administrator', 'Reviews incidents and oversees platform information.'],
          ['Emergency team leader', 'Consults incidents and coordinates authorized team records.'],
          ['Rescue team member', 'Monitors relevant incidents and submits observations.'],
          ['Citizen', 'Accesses reviewed public information, warnings and reporting features.'],
        ].map(([role, description], i) => <Reveal className="people-row" delay={i * 0.05} key={role}>
          <span>0{i + 1}</span><h3>{role}</h3><p>{description}</p>
        </Reveal>)}
      </div>
    </section>

    <section className="vision-story">
      <CinematicPhoto src="/imagery/amazon-fire-nasa.jpg" alt="Satellite view of the Amazon rainforest and smoke" className="vision-landscape" />
      <div className="vision-shade" />
      <Reveal className="vision-copy"><SectionLabel>Our vision</SectionLabel><h2>One planet.<br />A shared <em>responsibility.</em></h2><p>OEW explores how responsible use of space and aerial technologies can contribute to forest protection, biodiversity, environmental awareness and accessible wildfire information.</p></Reveal>
    </section>

    <section className="cta-section"><Reveal><p className="eyebrow">The OEW platform</p><h2>The future of wildfire awareness<br /><em>starts here.</em></h2><p>Explore how Earth observation can help us better understand and protect our planet.</p><a className="primary-button" href={OEW_APPLICATION_URL} target="_top">Get Started <ArrowRight size={18} /></a></Reveal></section>

  </main>
}

export default App
