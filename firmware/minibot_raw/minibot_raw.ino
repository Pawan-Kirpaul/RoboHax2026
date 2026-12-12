
#include <Arduino.h>
#include <Bluepad32.h>
#include <ESP32Servo.h>
#include <math.h>
#include "RouteBluetooth.h"

// false = laptop voice; true = original controller. Change then upload.
const bool USE_GAMEPAD_MODE = false;
// Active in voice mode; sensor must be fixed flat with Z upward.
const bool ENABLE_HEADING_HOLD = false;
const float YAW_SIGN = 1.0f;
const char* TOKEN = "change-this-token";
RouteBluetooth routeLink;
bool armed=false;
char session[17]="",buffer[192];
size_t used=0;
bool discarding=false;
unsigned long lastCommand=0,started=0,lastSequence=0;
unsigned linkGeneration=0;
bool matchClockStarted=false;
unsigned long matchStart=0;
uint8_t imuAddress=0x68;
bool readGyro(float& rate);
unsigned long remainingMs();
void routeLoop();
void imuSetup();
void imuTick();
void halt();

bool imuReady=true;
float yaw=0, gyroBias=0, desiredYaw=0;
unsigned long imuMicros=0;
float requestLeft=0, requestRight=0;
bool straightActive=false;


// ========================================
// LoR CORE V3 MINIBOT
// Y = JITTER
// X = +20 DEGREE TAP AND RETURN
// ========================================

const uint8_t IO_PINS[13] = {
  0, 32, 25, 26, 27, 14,
  12, 13, 15, 2, 4, 22, 21
};

Servo output[13];
ControllerPtr controller = nullptr;

// ========================================
// PLATFORM COVER - MG90D
// ========================================

const int S4_HOME = 160;
const int S9_HOME = 20;

const int S4_SCORE = 0;
const int S9_SCORE = 180;

const int S5_HOME = 180;

// ========================================
// FRONT FLIPPER - MG90S
// ========================================

const int S6_HOME = 0;
const int S7_HOME = 180;

const int S6_SCORE = 155;
const int S7_SCORE = 25;

// MOVEMENT SETTINGS
const int TAP_DEGREES = 20;
const int SERVO_STEP = 10;

// Wait between jitter commands
const unsigned long JITTER_WAIT_MS = 70;

// Wait before returning from X tap
const unsigned long TAP_WAIT_MS = 120;

// ========================================
// CURRENT ANGLES
// ========================================

int angle4 = S4_HOME;
int angle5 = S5_HOME;
int angle6 = S6_HOME;
int angle7 = S7_HOME;
int angle9 = S9_HOME;

// Save position before X tap
int savedAngle6 = S6_HOME;
int savedAngle7 = S7_HOME;

// ========================================
// ANIMATION STATES
// ========================================

enum FrontAction {
  FRONT_IDLE,
  JITTER_TAP,
  JITTER_RETURN,
  SINGLE_TAP
};

FrontAction frontAction = FRONT_IDLE;
unsigned long actionStarted = 0;

// ========================================
// DRIVE
// ========================================

const int DRIVE_DEADZONE = 50;
const float DRIVE_MAX_PCT = 100.0f;

const bool INVERT_RIGHT_STICK = false;

// ========================================
// PREVIOUS BUTTON STATES
// ========================================

uint8_t previousDpad = 0;

bool previousA = false;
bool previousB = false;
bool previousX = false;
bool previousY = false;

bool previousR1 = false;
bool previousL1 = false;
bool previousR2 = false;
bool previousL2 = false;

// ========================================
// SERVO CONTROL
// ========================================

void printAngles() {
  Serial.printf(
    "P4=%d P5=%d P6=%d P7=%d P9=%d\n",
    angle4,
    angle5,
    angle6,
    angle7,
    angle9
  );
}

void setFrontAngles(int p6, int p7) {
  angle6 = constrain(p6, 0, 180);
  angle7 = constrain(p7, 0, 180);

  output[6].write(angle6);
  output[7].write(angle7);

  Serial.printf(
    "FRONT: P6=%d P7=%d\n",
    angle6,
    angle7
  );
}

void updateServos() {
  angle4 = constrain(angle4, 0, 180);
  angle5 = constrain(angle5, 0, 180);
  angle6 = constrain(angle6, 0, 180);
  angle7 = constrain(angle7, 0, 180);
  angle9 = constrain(angle9, 0, 180);

  output[4].write(angle4);
  output[5].write(angle5);
  output[6].write(angle6);
  output[7].write(angle7);
  output[9].write(angle9);

  printAngles();
}

void startupPosition() {
  frontAction = FRONT_IDLE;

  angle4 = S4_HOME;
  angle5 = S5_HOME;
  angle6 = S6_HOME;
  angle7 = S7_HOME;
  angle9 = S9_HOME;

  updateServos();
}

// ========================================
// Y BUTTON - JITTER
// 20 -> HOME -> FULL FLIP
// ========================================

void startJitter() {
  // Cancel any previous action
  frontAction = FRONT_IDLE;

  // Start at home for consistent movement
  setFrontAngles(S6_HOME, S7_HOME);

  // First move: +20 / -20
  setFrontAngles(
    S6_HOME + TAP_DEGREES,
    S7_HOME - TAP_DEGREES
  );

  actionStarted = millis();
  frontAction = JITTER_TAP;

  Serial.println("Y: JITTER STARTED");
}

void updateFrontAction() {
  unsigned long now = millis();

  if (frontAction == JITTER_TAP) {

    if (now - actionStarted >= JITTER_WAIT_MS) {

      // Return to home
      setFrontAngles(S6_HOME, S7_HOME);

      actionStarted = now;
      frontAction = JITTER_RETURN;

      Serial.println("JITTER: RETURN HOME");
    }
  }

  else if (frontAction == JITTER_RETURN) {

    if (now - actionStarted >= JITTER_WAIT_MS) {

      // Full flip
      setFrontAngles(S6_SCORE, S7_SCORE);

      frontAction = FRONT_IDLE;

      Serial.println("JITTER: FULL FLIP");
    }
  }

  else if (frontAction == SINGLE_TAP) {

    if (now - actionStarted >= TAP_WAIT_MS) {

      // Return to original position
      setFrontAngles(savedAngle6, savedAngle7);

      frontAction = FRONT_IDLE;

      Serial.println("X: RETURNED TO OLD POSITION");
    }
  }
}

// ========================================
// X BUTTON - +20 AND RETURN
// ========================================

void startSingleTap() {

  // Save where the ramp currently is
  savedAngle6 = angle6;
  savedAngle7 = angle7;

  // Move 20 degrees in opposite directions
  int tap6 = constrain(
    savedAngle6 + TAP_DEGREES,
    0,
    180
  );

  int tap7 = constrain(
    savedAngle7 - TAP_DEGREES,
    0,
    180
  );

  setFrontAngles(tap6, tap7);

  actionStarted = millis();
  frontAction = SINGLE_TAP;

  Serial.println("X: 20 DEGREE TAP");
}

// ========================================
// FRONT HOME AND SCORE
// ========================================

void frontHome() {
  frontAction = FRONT_IDLE;

  setFrontAngles(S6_HOME, S7_HOME);

  Serial.println("FRONT HOME");
}

void frontScore() {
  frontAction = FRONT_IDLE;

  setFrontAngles(S6_SCORE, S7_SCORE);

  Serial.println("FRONT FULL FLIP");
}

// ========================================
// MOTOR SETUP
// ========================================

void configureDriveMotor(int port) {
  output[port].setPeriodHertz(50);

  output[port].attach(
    IO_PINS[port],
    1000,
    2000
  );

  output[port].write(90);
}

void configurePositionServo(int port) {
  output[port].setPeriodHertz(50);

  output[port].attach(
    IO_PINS[port],
    500,
    2500
  );
}

// ========================================
// DRIVE CONTROL
// ========================================

void writeDrive(int leftAngle, int rightAngle) {
  leftAngle = constrain(leftAngle, 0, 180);
  rightAngle = constrain(rightAngle, 0, 180);
  // Invert the left drive group (ports 1, 2, 3); neutral 90 remains 90.
  leftAngle = 180 - leftAngle;

  for (int i = 1; i <= 3; i++) {
    output[i].write(leftAngle);
  }

  for (int i = 10; i <= 12; i++) {
    output[i].write(rightAngle);
  }
}

void stopDrive() {
  writeDrive(90, 90);
}

float applyDeadzone(float value) {
  const float deadzone =
    DRIVE_DEADZONE / 512.0f;

  if (fabsf(value) < deadzone) {
    return 0.0f;
  }

  if (value > 0.0f) {
    return (value - deadzone) /
           (1.0f - deadzone);
  }

  return (value + deadzone) /
         (1.0f - deadzone);
}

void updateDrive() {
  if (controller == nullptr ||
      !controller->isConnected() ||
      !controller->isGamepad()) {

    stopDrive();
    return;
  }

  float forward =
    -controller->axisRX() / 512.0f;

  if (INVERT_RIGHT_STICK) {
    forward = -forward;
  }

  float turn =
    controller->axisY() / 512.0f;

  forward = constrain(forward, -1.0f, 1.0f);
  turn = constrain(turn, -1.0f, 1.0f);

  forward = applyDeadzone(forward);
  turn = applyDeadzone(turn);

  float left = forward + turn;
  float right = forward - turn;

  float maximum = max(
    fabsf(left),
    fabsf(right)
  );

  if (maximum > 1.0f) {
    left /= maximum;
    right /= maximum;
  }

  left *= DRIVE_MAX_PCT / 100.0f;
  right *= DRIVE_MAX_PCT / 100.0f;

  int leftAngle = constrain(
    (int)roundf(90 + left * 90),
    0,
    180
  );

  int rightAngle = constrain(
    (int)roundf(90 + right * 90),
    0,
    180
  );

  writeDrive(leftAngle, rightAngle);
}

// ========================================
// CONTROLLER CONNECTION
// ========================================

void resetButtonStates() {
  previousDpad = 0;

  previousA = false;
  previousB = false;
  previousX = false;
  previousY = false;

  previousR1 = false;
  previousL1 = false;
  previousR2 = false;
  previousL2 = false;
}

void onConnectedController(ControllerPtr ctl) {
  if (controller != nullptr) return;

  controller = ctl;
  resetButtonStates();

  ctl->setColorLED(0, 255, 0);

  BP32.enableNewBluetoothConnections(false);

  Serial.println("Controller connected");
}

void onDisconnectedController(ControllerPtr ctl) {
  if (controller != ctl) return;

  controller = nullptr;
  resetButtonStates();

  frontAction = FRONT_IDLE;

  stopDrive();

  BP32.enableNewBluetoothConnections(USE_GAMEPAD_MODE);

  Serial.println("Controller disconnected");
}

// ========================================
// GAMEPAD CONTROLS
// ========================================

void updateControls() {
  if (controller == nullptr ||
      !controller->isConnected() ||
      !controller->isGamepad()) {
    return;
  }

  uint8_t dpad = controller->dpad();

  const uint8_t DPAD_UP = 0x01;
  const uint8_t DPAD_DOWN = 0x02;

  bool platformChanged = false;

  // =====================================
  // D-PAD UP: FRONT +10 / -10
  // =====================================

  if ((dpad & DPAD_UP) &&
      !(previousDpad & DPAD_UP)) {

    frontAction = FRONT_IDLE;

    setFrontAngles(
      angle6 + SERVO_STEP,
      angle7 - SERVO_STEP
    );
  }

  // =====================================
  // D-PAD DOWN: FRONT -10 / +10
  // =====================================

  if ((dpad & DPAD_DOWN) &&
      !(previousDpad & DPAD_DOWN)) {

    frontAction = FRONT_IDLE;

    setFrontAngles(
      angle6 - SERVO_STEP,
      angle7 + SERVO_STEP
    );
  }

  bool aPressed = controller->a();
  bool bPressed = controller->b();
  bool xPressed = controller->x();
  bool yPressed = controller->y();

  // A: PLATFORM +10 / -10
  if (aPressed && !previousA) {

    angle4 += SERVO_STEP;
    angle9 -= SERVO_STEP;

    platformChanged = true;
  }

  // B: PLATFORM -10 / +10
  if (bPressed && !previousB) {

    angle4 -= SERVO_STEP;
    angle9 += SERVO_STEP;

    platformChanged = true;
  }

  bool r1Pressed = controller->r1();
  bool l1Pressed = controller->l1();

  bool r2Pressed =
    (controller->r2() > 50) ||
    ((controller->buttons() & 0x0080) != 0);

  bool l2Pressed =
    (controller->l2() > 50) ||
    ((controller->buttons() & 0x0040) != 0);

  // L1: PLATFORM HOME
  if (l1Pressed && !previousL1) {

    angle4 = S4_HOME;
    angle9 = S9_HOME;

    platformChanged = true;
  }

  // R1: PLATFORM SCORE
  if (r1Pressed && !previousR1) {

    angle4 = S4_SCORE;
    angle9 = S9_SCORE;

    platformChanged = true;
  }

  if (platformChanged) {
    angle4 = constrain(angle4, 0, 180);
    angle9 = constrain(angle9, 0, 180);

    output[4].write(angle4);
    output[9].write(angle9);
  }

  // Y: JITTER + FULL FLIP
  if (yPressed && !previousY &&
      !l2Pressed && !r2Pressed) {

    startJitter();
  }

  // X: QUICK +20 AND RETURN
  if (xPressed && !previousX &&
      !l2Pressed && !r2Pressed) {

    startSingleTap();
  }

  // R2: FULL FLIP DIRECTLY
  if (r2Pressed && !previousR2 &&
      !l2Pressed) {

    frontScore();
  }

  // L2: RETURN HOME
  if (l2Pressed && !previousL2) {

    frontHome();
  }

  previousDpad = dpad;

  previousA = aPressed;
  previousB = bPressed;
  previousX = xPressed;
  previousY = yPressed;

  previousR1 = r1Pressed;
  previousL1 = l1Pressed;
  previousR2 = r2Pressed;
  previousL2 = l2Pressed;
}

// ========================================
// SETUP
// ========================================

void setup() {
  Serial.begin(115200);

  // LEFT DRIVE: 1-3
  for (int i = 1; i <= 3; i++) {
    configureDriveMotor(i);
  }

  // PLATFORM: 4 AND 9
  configurePositionServo(4);
  configurePositionServo(9);

  // EXISTING PORT 5
  configurePositionServo(5);

  // FRONT FLIPPER: 6 AND 7
  configurePositionServo(6);
  configurePositionServo(7);

  // RIGHT DRIVE: 10-12
  for (int i = 10; i <= 12; i++) {
    configureDriveMotor(i);
  }

  stopDrive();
  startupPosition();

  BP32.setup(
    &onConnectedController,
    &onDisconnectedController
  );

  BP32.enableVirtualDevice(false);
  BP32.enableNewBluetoothConnections(USE_GAMEPAD_MODE);


  if (!USE_GAMEPAD_MODE && !routeLink.begin()) {
    Serial.println("Bluetooth service failed; reset required.");
    while(true) { stopDrive(); delay(100); }
  }
  Serial.println(USE_GAMEPAD_MODE ? "CONTROLLER MODE" : "VOICE MODE: MiniBot-Route");
  Serial.println("LoR CORE V3 READY");

  Serial.println("Y: 20 -> HOME -> FULL FLIP");
  Serial.println("X: +20 -> PREVIOUS POSITION");
  Serial.println("R2: DIRECT FULL FLIP");
  Serial.println("L2: FRONT HOME");
  Serial.println("DPAD UP/DOWN: FRONT +/-10");
  Serial.println("A/B: PLATFORM +/-10");
  Serial.println(USE_GAMEPAD_MODE ? "CONTROLLER DRIVE: 100%" : "RAW VOICE: FULL OUTPUT; NO IMU");
}

// ========================================
// MAIN LOOP
// ========================================

void loop() {
  BP32.update();


  if (USE_GAMEPAD_MODE) {
    updateControls();
    updateFrontAction();
    updateDrive();
  } else {
    routeLoop();
    if(armed) updateFrontAction();
  }
  delay(1);
}

// Protocol v3. No motion is accepted without arm, fresh sequence and ready IMU.
unsigned long remainingMs() {
  if(!matchClockStarted) return 90000;
  unsigned long elapsed=millis()-matchStart;
  return elapsed>=90000?0:90000-elapsed;
}
void drive(float l,float r) {
  requestLeft=l; requestRight=r;
  bool straight=fabsf(l-r)<.001f && fabsf(l)>.001f;
  if(straight && !straightActive) desiredYaw=yaw;
  straightActive=straight;
  writeDrive(roundf(90+l*90),roundf(90+r*90));
}
void halt(){drive(0,0);armed=false;frontAction=FRONT_IDLE;}
void acknowledge(const char* id,unsigned long sequence){routeLink.printf("MB2 %s %lu %d\n",id,sequence,armed?1:0);}
void command(char* data){
  char version[9],key[65],id[17],mode,extra;
  unsigned long sequence;float l,r;
  if(sscanf(data,"%8s %64s %16s %lu %c %f %f %c",version,key,id,&sequence,&mode,&l,&r,&extra)!=7){halt();return;}
  if(strcmp(version,"MB2")||strcmp(key,TOKEN)){halt();return;}
  if(!isfinite(l)||!isfinite(r)||fabsf(l)>1.0f||fabsf(r)>1.0f){halt();acknowledge(id,sequence);return;}
  if(mode=='V' && l==0 && r==0){
    routeLink.printf("IMUV %s %lu 6 %d %.3f %lu\n",id,sequence,imuReady?1:0,yaw,remainingMs());return;
  }
  if(mode=='Q' && l==0 && r==0){
    if(imuReady)routeLink.printf("IMUY %s %lu %.3f\n",id,sequence,yaw);
    else halt();
    return;
  }
  if(mode=='Z' && l==0 && r==0){
    halt();
    if(imuReady){yaw=0;desiredYaw=0;routeLink.printf("IMUZ %s %lu 0\n",id,sequence);}
    return;
  }
  if(mode=='R' && l==0 && r==0){
    // Explicit between-run action. Ordinary Stop/Zero never restart the clock.
    halt();matchClockStarted=false;matchStart=0;
    routeLink.printf("IMUR %s %lu 0\n",id,sequence);return;
  }
  if(mode=='H'){halt();}
  else if(mode=='A'){
    if(remainingMs()==0||l!=0||r!=0){halt();acknowledge(id,sequence);return;}
    if(!armed&&strcmp(id,session)){
      strncpy(session,id,sizeof(session)-1);session[sizeof(session)-1]=0;
      lastCommand=millis();lastSequence=sequence;armed=true;drive(0,0);
      if(!matchClockStarted){matchClockStarted=true;matchStart=millis();}
    }
  }
  else if(mode=='D'||mode=='E'){
    if(!armed||remainingMs()==0||strcmp(id,session)||(int32_t)(sequence-lastSequence)<=0){halt();acknowledge(id,sequence);return;}
    lastSequence=sequence;lastCommand=millis();
    if(mode=='D')drive(l,r);
    else {
      int action=roundf(l*100);
      if(r!=0||fabsf(l-action*.01f)>.0001f){halt();acknowledge(id,sequence);return;}
      drive(0,0);
      switch(action){
      case 1:frontScore();break;
      case 2:frontHome();break;
      case 3:startSingleTap();break;
      case 4:startJitter();break;
      case 5:angle4=S4_SCORE;angle9=S9_SCORE;output[4].write(angle4);output[9].write(angle9);break;
      case 6:angle4=S4_HOME;angle9=S9_HOME;output[4].write(angle4);output[9].write(angle9);break;
      case 7:angle4=180;angle9=0;output[4].write(angle4);output[9].write(angle9);break;
      default:halt();break;
      }
    }
  }else halt();
  acknowledge(id,sequence);
}
void routeLoop(){
  if(linkGeneration!=routeLink.generation()||routeLink.failed()){
    linkGeneration=routeLink.generation();halt();used=0;discarding=false;
    while(routeLink.available())routeLink.read();
  }
  if(!routeLink.hasClient()||(armed&&(millis()-lastCommand>350||remainingMs()==0)))halt();
  int count=0;
  while(routeLink.available()&&count++<512){
    char c=(char)routeLink.read();
    if(c=='\r')continue;
    if(c=='\n'){
      if(!discarding&&used){buffer[used]=0;command(buffer);}
      used=0;discarding=false;
    }else if(!discarding){
      if(used<sizeof(buffer)-1)buffer[used++]=c;
      else{halt();used=0;discarding=true;}
    }
  }
}

