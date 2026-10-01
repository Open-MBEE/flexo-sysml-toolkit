package PartialSensorModel {
    private import MissingLibrary::*;

    part def Sensor :> MissingBase {
        attribute reading : MissingScalar;
    }

    part mainSensor : Sensor;
}
