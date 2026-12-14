import SwiftUI
import SceneKit
import UIKit

// Original generic teaching model, not a representation of any actual listing.
// Coordinate system: meters approximately; X lateral, Y up, Z longitudinal.
@MainActor final class WalkaroundScene: ObservableObject {
    let scene = SCNScene()
    let camera = SCNNode()
    private let paint = SCNMaterial()
    private var yaw: Float = 0.72
    init() {
        scene.background.contents = UIColor(red:0.09,green:0.12,blue:0.16,alpha:1)
        paint.diffuse.contents = UIColor(red:0.12,green:0.32,blue:0.43,alpha:1)
        paint.lightingModel = .physicallyBased
        paint.metalness.contents = 0.72
        paint.roughness.contents = 0.26
        let tire = material(UIColor(white:0.045,alpha:1),0.04,0.82)
        let metal = material(UIColor(white:0.65,alpha:1),0.88,0.30)
        let dark = material(UIColor(white:0.095,alpha:1),0.25,0.55)
        let glass = material(UIColor(red:0.10,green:0.20,blue:0.27,alpha:1),0.30,0.16)
        let white = material(UIColor(white:0.95,alpha:1),0.3,0.22)
        let red = material(UIColor(red:0.78,green:0.035,blue:0.06,alpha:1),0.15,0.30)
        let car = SCNNode()
        scene.rootNode.addChildNode(car)
        // Sculpted cross sections produce a continuous rounded outer body,
        // rather than stacking rectangular boxes for the vehicle shell.
        let body: [(Float,Float,Float,Float,Float)] = [
            (-2.22,0.72,0.40,0.77,0.80),(-2.02,0.91,0.36,0.91,0.79),
            (-1.65,0.98,0.36,1.00,0.83),(-1.05,0.98,0.37,1.03,0.88),
            (-0.35,0.96,0.37,1.06,0.88),(0.5,0.97,0.36,1.04,0.85),
            (1.18,0.97,0.36,0.99,0.82),(1.85,0.91,0.38,0.85,0.74),
            (2.15,0.74,0.43,0.73,0.65)]
        let shell = loft(body, material:paint)
        car.addChildNode(shell)
        // Tapered cabin with a dark glazed greenhouse and painted roof.
        let cabin: [(Float,Float,Float,Float,Float)] = [
            (-1.28,0.73,0.94,1.08,0.68),(-0.84,0.79,0.99,1.43,0.73),
            (-0.36,0.79,0.99,1.61,0.74),(0.53,0.77,0.99,1.60,0.73),
            (1.03,0.72,0.96,1.38,0.67),(1.39,0.64,0.91,1.02,0.59)]
        car.addChildNode(loft(cabin, material:glass))
        box(car,0.0,1.594,0.05,1.25,0.065,1.48,0.06,paint)
        // Door pillars, seams, handles, side mirrors and rocker trim.
        for side: Float in [-1,1] {
            for z:Float in [-0.66,0.22,0.86] {
                box(car,side*0.76,1.26,z,0.055,0.49,0.075,0.02,dark)
            }
            for z:Float in [-0.62,0.65] {
                box(car,side*0.978,0.80,z,0.045,0.048,0.20,0.015,metal)
                box(car,side*0.975,0.64,z+0.28,0.013,0.44,0.014,0,dark)
            }
            box(car,side*0.94,0.43,0,0.10,0.12,2.3,0.035,dark)
            box(car,side*0.98,1.16,0.95,0.28,0.13,0.27,0.06,paint)
            for axle:Float in [-1.43,1.38] {
                let wheel = SCNNode()
                wheel.position = SCNVector3(side*0.94,0.37,axle)
                wheel.eulerAngles.z = .pi/2
                let rubber = SCNCylinder(radius:0.37,height:0.245)
                rubber.radialSegmentCount = 64
                rubber.materials = [tire]
                wheel.addChildNode(SCNNode(geometry:rubber))
                let rim = SCNCylinder(radius:0.268,height:0.255)
                rim.radialSegmentCount = 48
                rim.materials = [metal]
                wheel.addChildNode(SCNNode(geometry:rim))
                let hub = SCNCylinder(radius:0.19,height:0.26)
                hub.materials = [dark]
                wheel.addChildNode(SCNNode(geometry:hub))
                for spoke in 0..<10 {
                    let theta = Float(spoke) * .pi / 5
                    let piece = SCNBox(width:0.038,height:0.265,length:0.20,chamferRadius:0.009)
                    piece.materials = [metal]
                    let node = SCNNode(geometry:piece)
                    node.position = SCNVector3(sin(theta)*0.12,0,cos(theta)*0.12)
                    node.eulerAngles.y = theta
                    wheel.addChildNode(node)
                }
                car.addChildNode(wheel)
            }
            box(car,side*0.64,0.78,2.095,0.43,0.115,0.12,0.045,white)
            box(car,side*0.63,0.82,-2.105,0.46,0.12,0.10,0.035,red)
            box(car,side*0.64,0.50,2.09,0.31,0.08,0.10,0.02,dark)
        }
        box(car,0,0.60,2.15,1.02,0.27,0.09,0.07,dark)
        for n in 0..<5 {
            box(car,0,0.51+Float(n)*0.038,2.205,0.91,0.012,0.025,0,metal)
        }
        box(car,0,0.50,-2.14,1.12,0.12,0.09,0.02,dark)
        box(car,0,0.80,-2.16,0.31,0.14,0.018,0.01,white)
        let floor = SCNFloor()
        floor.reflectivity = 0.18
        floor.reflectionFalloffEnd = 7
        floor.materials = [material(UIColor(white:0.23,alpha:1),0.10,0.42)]
        scene.rootNode.addChildNode(SCNNode(geometry:floor))
        light(type:.area, color:.white, intensity:1800, position:SCNVector3(4,6,4),shadow:true)
        light(type:.omni, color:UIColor(red:0.7,green:0.83,blue:1,alpha:1), intensity:650, position:SCNVector3(-4,3,-3),shadow:false)
        light(type:.omni, color:UIColor(red:1,green:0.88,blue:0.72,alpha:1), intensity:350, position:SCNVector3(0,4,-5),shadow:false)
        light(type:.ambient,color:.white,intensity:280,position:SCNVector3Zero,shadow:false)
        // Soft studio reflection environment, generated locally without image assets.
        let renderer = UIGraphicsImageRenderer(size:CGSize(width:1024,height:512))
        scene.lightingEnvironment.contents = renderer.image { c in
            UIColor(white:0.22,alpha:1).setFill(); c.fill(CGRect(x:0,y:0,width:1024,height:512))
            UIColor(white:0.85,alpha:1).setFill(); c.fill(CGRect(x:80,y:70,width:360,height:100))
            UIColor(white:0.65,alpha:1).setFill(); c.fill(CGRect(x:600,y:100,width:300,height:80))
            UIColor(white:0.44,alpha:1).setFill(); c.fill(CGRect(x:0,y:250,width:1024,height:35))
        }
        scene.lightingEnvironment.intensity = 0.75
        camera.camera = SCNCamera()
        camera.camera?.fieldOfView = 39
        camera.camera?.zNear = 0.1
        camera.camera?.zFar = 60
        scene.rootNode.addChildNode(camera)
        rotate(0)
    }
    func rotate(_ delta: Float) {
        yaw += delta
        camera.position = SCNVector3(sin(yaw)*7.1,2.65,cos(yaw)*7.1)
        camera.look(at:SCNVector3(0,0.75,0))
    }
    func view(_ angle:Float) { yaw=angle; rotate(0) }
    func setPaint(_ color:UIColor) { paint.diffuse.contents=color }
    private func material(_ color:UIColor,_ metallic:CGFloat,_ roughness:CGFloat)->SCNMaterial {
        let m=SCNMaterial(); m.lightingModel = .physicallyBased
        m.diffuse.contents=color; m.metalness.contents=metallic; m.roughness.contents=roughness
        return m
    }
    private func box(_ p:SCNNode,_ x:Float,_ y:Float,_ z:Float,_ w:CGFloat,_ h:CGFloat,_ l:CGFloat,_ r:CGFloat,_ m:SCNMaterial) {
        let g=SCNBox(width:w,height:h,length:l,chamferRadius:r); g.materials=[m]
        let node=SCNNode(geometry:g); node.position=SCNVector3(x,y,z); p.addChildNode(node)
    }
    private func light(type:SCNLight.LightType,color:UIColor,intensity:CGFloat,position:SCNVector3,shadow:Bool) {
        let n=SCNNode(); let l=SCNLight(); l.type=type; l.color=color; l.intensity=intensity
        l.castsShadow=shadow; l.shadowRadius=5; l.shadowSampleCount=16
        n.light=l; n.position=position; scene.rootNode.addChildNode(n)
        if type == .area { n.look(at:SCNVector3(0,0,0)) }
    }
    private func loft(_ stations:[(Float,Float,Float,Float,Float)],material:SCNMaterial)->SCNNode {
        let count=32
        var vertices=[SCNVector3](), indices=[Int32]()
        for (z,w,bottom,top,shoulder) in stations {
            for i in 0..<count {
                let a=Float(i)*2*Float.pi/Float(count)
                let h=(sin(a)+1)/2
                let sideWidth=w+(shoulder-w)*max(0,sin(a))
                vertices.append(SCNVector3(cos(a)*sideWidth,bottom+(top-bottom)*h,z))
            }
        }
        for s in 0..<(stations.count-1) {
            for i in 0..<count {
                let a=Int32(s*count+i),b=Int32(s*count+(i+1)%count),c=a+Int32(count),d=b+Int32(count)
                indices += [a,b,c,b,d,c]
            }
        }
        for i in 1..<(count-1) {
            indices += [0,Int32(i+1),Int32(i)]
            let end=Int32((stations.count-1)*count)
            indices += [end,end+Int32(i),end+Int32(i+1)]
        }
        var normals=Array(repeating:SCNVector3Zero,count:vertices.count)
        for k in stride(from:0,to:indices.count,by:3) {
            let a=Int(indices[k]), b=Int(indices[k+1]), c=Int(indices[k+2])
            let u=SCNVector3(vertices[b].x-vertices[a].x,vertices[b].y-vertices[a].y,vertices[b].z-vertices[a].z)
            let v=SCNVector3(vertices[c].x-vertices[a].x,vertices[c].y-vertices[a].y,vertices[c].z-vertices[a].z)
            let n=SCNVector3(u.y*v.z-u.z*v.y,u.z*v.x-u.x*v.z,u.x*v.y-u.y*v.x)
            for i in [a,b,c] { normals[i]=SCNVector3(normals[i].x+n.x,normals[i].y+n.y,normals[i].z+n.z) }
        }
        normals=normals.map { n in
            let len=sqrt(n.x*n.x+n.y*n.y+n.z*n.z)
            return len>0.0001 ? SCNVector3(n.x/len,n.y/len,n.z/len) : SCNVector3(0,1,0)
        }
        let geometry=SCNGeometry(sources:[SCNGeometrySource(vertices:vertices),SCNGeometrySource(normals:normals)],elements:[SCNGeometryElement(indices:indices,primitiveType:.triangles)])
        geometry.materials=[material]
        return SCNNode(geometry:geometry)
    }
}

struct VehicleWalkaroundLab: View {
    @StateObject private var model=WalkaroundScene()
    @State private var zone=0
    private let zones=[
        ("Front exterior","Check headlights, windshield and visible damage. Verify actual safety equipment before describing it.",Float(0.20)),
        ("Driver side","Review door operation, tires, wheels and visible condition. Confirm measurements with the actual vehicle.",Float.pi/2),
        ("Rear exterior","Demonstrate cargo access and visible lighting. Do not assume towing capacity or camera equipment.",Float.pi),
        ("Passenger side","Inspect visible body panels and tires. Discuss accessibility needs without making assumptions.",Float.pi*1.5)]
    var body:some View {
        ScrollView {
            VStack(alignment:.leading,spacing:18) {
                Text("Vehicle presentation studio").font(.title2.bold())
                Text("Original fictional 3D training vehicle. Not a real make, model, specification or listing.").font(.footnote).foregroundStyle(.secondary)
                SceneView(scene:model.scene,pointOfView:model.camera,options:[.autoenablesDefaultLighting],preferredFramesPerSecond:30,antialiasingMode:.multisampling4X)
                    .frame(height:330).clipShape(RoundedRectangle(cornerRadius:20))
                    .accessibilityLabel("Illustrative three-dimensional vehicle exterior")
                    .accessibilityIdentifier("walkaround.vehicle")
                HStack {
                    Button("Rotate left",systemImage:"rotate.left") { model.rotate(-0.35) }.accessibilityIdentifier("walkaround.rotateLeft")
                    Spacer()
                    Button("Rotate right",systemImage:"rotate.right") { model.rotate(0.35) }
                }.buttonStyle(.bordered)
                HStack {
                    Button("Blue") { model.setPaint(UIColor(red:0.12,green:0.32,blue:0.43,alpha:1)) }
                    Button("Silver") { model.setPaint(UIColor(white:0.66,alpha:1)) }.accessibilityIdentifier("walkaround.silver")
                    Button("Red") { model.setPaint(UIColor(red:0.48,green:0.035,blue:0.06,alpha:1)) }
                }.buttonStyle(.bordered)
                Picker("Inspection position",selection:$zone) {
                    ForEach(zones.indices,id:\.self) { i in Text(zones[i].0).tag(i) }
                }.onChange(of:zone) { _,value in model.view(zones[value].2) }
                Text(zones[zone].0).font(.headline)
                Text(zones[zone].1)
                Text("Practice explaining the selected area in customer-friendly language, then verify details on an actual vehicle.").font(.callout)
            }.padding().frame(maxWidth:900)
        }.navigationTitle("3D Walkaround")
    }
}
