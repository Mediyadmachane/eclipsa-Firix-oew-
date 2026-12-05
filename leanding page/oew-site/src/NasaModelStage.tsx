import { useMemo, useRef } from 'react'
import { Canvas, useFrame, useLoader, useThree } from '@react-three/fiber'
import { useGLTF } from '@react-three/drei'
import { useInView, useReducedMotion, useScroll } from 'framer-motion'
import type { MotionValue } from 'framer-motion'
import * as THREE from 'three'

type ModelKind = 'suomi-npp' | 'ingenuity'

function ScrollCamera({ progress, model }: { progress: MotionValue<number>; model: ModelKind }) {
  const { camera } = useThree()
  const reduceMotion = useReducedMotion()
  const targetX = model === 'suomi-npp' ? 0.9 : 0
  const start = useMemo(() => new THREE.Vector3(targetX + (model === 'suomi-npp' ? 1.25 : 3.1), 2.25, 6), [model, targetX])
  const end = useMemo(() => new THREE.Vector3(targetX + (model === 'suomi-npp' ? -1.25 : -2.2), 1.2, 6.4), [model, targetX])
  useFrame(() => {
    camera.position.lerpVectors(start, end, reduceMotion ? 0.5 : progress.get())
    camera.lookAt(targetX, model === 'suomi-npp' ? -0.2 : 0, 0)
  })
  return null
}

function FloatingModel({ model }: { model: ModelKind }) {
  const root = useRef<THREE.Group>(null)
  const reduceMotion = useReducedMotion()
  const { scene } = useGLTF(model === 'suomi-npp' ? '/models/suomi-npp.glb' : '/models/ingenuity.glb')
  const fitted = useMemo(() => {
    const object = scene.clone(true)
    const bounds = new THREE.Box3().setFromObject(object)
    const size = bounds.getSize(new THREE.Vector3())
    const center = bounds.getCenter(new THREE.Vector3())
    object.traverse((child) => {
      if (child instanceof THREE.Mesh) {
        child.castShadow = true
        child.receiveShadow = true
      }
    })
    return { object, offset: center.multiplyScalar(-1), scale: 3.25 / Math.max(size.x, size.y, size.z) }
  }, [scene])

  useFrame(({ clock }, delta) => {
    if (!root.current) return
    if (reduceMotion) return
    root.current.rotation.y += delta * (model === 'suomi-npp' ? 0.075 : 0.055)
    root.current.rotation.x = Math.sin(clock.elapsedTime * 0.22) * 0.035
    root.current.position.y = Math.sin(clock.elapsedTime * 0.48) * 0.065
  })

  return <group ref={root}>
    <group position={fitted.offset} scale={fitted.scale}>
      <primitive object={fitted.object} />
    </group>
  </group>
}

function EarthTarget() {
  const [surface, clouds] = useLoader(THREE.TextureLoader, [
    '/earth/earth-atmos-2048.jpg',
    '/earth/earth-clouds-1024.png',
  ])
  surface.colorSpace = THREE.SRGBColorSpace
  surface.anisotropy = 8
  clouds.anisotropy = 8
  return <group position={[0.9, -2.7, -0.35]}>
    <mesh>
      <sphereGeometry args={[0.86, 48, 48]} />
      <meshStandardMaterial map={surface} roughness={0.88} />
    </mesh>
    <mesh scale={1.006}>
      <sphereGeometry args={[0.86, 48, 48]} />
      <meshPhongMaterial map={clouds} transparent opacity={0.3} depthWrite={false} />
    </mesh>
  </group>
}

function SensorFootprint() {
  return <mesh position={[0.45, -1.6, -0.25]} rotation={[0.08, 0, -0.08]}>
    <coneGeometry args={[0.9, 2, 40, 1, true]} />
    <meshBasicMaterial color="#ff9b50" transparent opacity={0.085} side={THREE.DoubleSide} depthWrite={false} blending={THREE.AdditiveBlending} />
  </mesh>
}

function ModelScene({ model, progress }: { model: ModelKind; progress: MotionValue<number> }) {
  return <>
    <ScrollCamera progress={progress} model={model} />
    <ambientLight intensity={1.05} />
    <directionalLight position={[4, 5, 5]} intensity={4.6} color="#e2f1ff" />
    <directionalLight position={[-4, 1, -3]} intensity={2} color="#70a9d1" />
    <pointLight position={[1, -1, 4]} intensity={2} color="#ffca90" />
    {model === 'suomi-npp' && <><EarthTarget /><SensorFootprint /></>}
    <FloatingModel model={model} />
  </>
}

export default function NasaModelStage({ model }: { model: ModelKind }) {
  const stage = useRef<HTMLDivElement>(null)
  const inView = useInView(stage, { once: true, margin: '180px' })
  const { scrollYProgress } = useScroll({ target: stage, offset: ['start end', 'end start'] })
  return <div ref={stage} className="nasa-model-canvas">
    {inView && <Canvas camera={{ position: [3.5, 2.25, 6], fov: 40 }} dpr={[1, 1.5]}
      gl={{ antialias: true, alpha: true }} shadows
      onCreated={({ gl }) => gl.setClearColor('#02050a', 0)}>
      <ModelScene model={model} progress={scrollYProgress} />
    </Canvas>}
  </div>
}
