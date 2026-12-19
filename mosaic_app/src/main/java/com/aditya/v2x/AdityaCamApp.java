/*
 * Copyright (c) 2020 Fraunhofer FOKUS and others. All rights reserved.
 *
 * See the NOTICE file(s) distributed with this work for additional
 * information regarding copyright ownership.
 *
 * This program and the accompanying materials are made available under the
 * terms of the Eclipse Public License 2.0 which is available at
 * http://www.eclipse.org/legal/epl-2.0
 *
 * SPDX-License-Identifier: EPL-2.0
 *
 * Contact: mosaic@fokus.fraunhofer.de
 */

package com.aditya.v2x;

import org.eclipse.mosaic.fed.application.ambassador.simulation.communication.AdHocModuleConfiguration;
import org.eclipse.mosaic.fed.application.ambassador.simulation.communication.CamBuilder;
import org.eclipse.mosaic.fed.application.ambassador.simulation.communication.ReceivedAcknowledgement;
import org.eclipse.mosaic.fed.application.ambassador.simulation.communication.ReceivedV2xMessage;
import org.eclipse.mosaic.fed.application.app.AbstractApplication;
import org.eclipse.mosaic.fed.application.app.api.CommunicationApplication;
import org.eclipse.mosaic.fed.application.app.api.VehicleApplication;
import org.eclipse.mosaic.fed.application.app.api.os.VehicleOperatingSystem;
import org.eclipse.mosaic.interactions.communication.V2xMessageTransmission;
import org.eclipse.mosaic.lib.enums.AdHocChannel;
import org.eclipse.mosaic.lib.objects.vehicle.VehicleData;
import org.eclipse.mosaic.lib.enums.VehicleStopMode;
import org.eclipse.mosaic.lib.util.SerializationUtils;
import org.eclipse.mosaic.lib.util.scheduling.Event;
import org.eclipse.mosaic.rti.TIME;
import org.eclipse.mosaic.lib.geo.GeoUtils;
import org.eclipse.mosaic.lib.geo.GeoPoint;

import java.io.IOException;
import java.io.Serializable;

import javax.annotation.Nonnull;
import javax.annotation.Nullable;

/**
 * AdityaCamApp
 *
 * This application:
 * 1. Enables the vehicle's ad-hoc communication module.
 * 2. Sends CAM messages periodically.
 * 3. Adds custom user-tagged data to the CAM.
 * 4. Receives V2X messages from other vehicles.
 */
public class AdityaCamApp
        extends AbstractApplication<VehicleOperatingSystem>
        implements VehicleApplication, CommunicationApplication {

    /**
     * Serialization helper for custom CAM user-tagged data.
     */
    public static final SerializationUtils<MyComplexTaggedValue>
            DEFAULT_OBJECT_SERIALIZATION = new SerializationUtils<>();

    /**
     * Custom data attached to the CAM.
     */
    private static class MyComplexTaggedValue implements Serializable {

        public int fooInt;
        public String fooString;

        @Override
        public String toString() {
            return "MyComplexTaggedValue: fooInt="
                    + fooInt
                    + ", fooString="
                    + fooString;
        }
    }

    /**
     * Called when the application starts.
     */
    @Override
    public void onStartup() {

        /*
         * Enable the ad-hoc communication module.
         */
        getOs().getAdHocModule().enable(
                new AdHocModuleConfiguration()
                        .camMinimalPayloadLength(200L)
                        .addRadio()
                        .channel(AdHocChannel.CCH)
                        .power(50)
                        .create()
        );

        /*
         * Clear startup marker for verification.
         */
        getLog().infoSimTime(
                this,
                "ADITYA_CAM_APP_STARTED"
        );

        /*
         * Schedule the first CAM transmission
         * one simulation second after startup.
         */
        getOs().getEventManager().addEvent(
                getOs().getSimulationTime() + TIME.SECOND,
                this
        );
    }

    /**
     * Called periodically by MOSAIC.
     *
     * A CAM is sent every simulation second.
     */
    @Override
    public void processEvent(Event event) {

        sendCam();

        /*
         * Schedule the next CAM after one second.
         */
        getOs().getEventManager().addEvent(
                getOs().getSimulationTime() + TIME.SECOND,
                this
        );
    }

    /**
     * Send a CAM through the MOSAIC ad-hoc communication module.
     */
    private void sendCam() {

        getLog().infoSimTime(
                this,
                "Sending CAM"
        );

        getOs().getAdHocModule().sendCam();
    }

    /**
     * Called when a V2X message is received from another vehicle.
     *
     * This allows us to verify vehicle-to-vehicle communication.
     */
    @Override
public void onMessageReceived(
        ReceivedV2xMessage receivedV2xMessage) {

  String receiverName = getOs().getVehicleData().getName(); 
 String senderName = receivedV2xMessage
            .getMessage()
            .getRouting()
            .getSource()
            .getSourceName();

    Object senderPosition = receivedV2xMessage
            .getMessage()
            .getRouting()
            .getSource()
            .getSourcePosition();

    getLog().infoSimTime(
            this,
            "ADITYA_CAM_RECEIVED"
                    + " | Sender=" + senderName
                    + " | Position=" + senderPosition
    );
        double distanceMeters = GeoUtils.distanceBetween(
                getOs().getPosition(),
                (GeoPoint) senderPosition
        );
String riskLevel;

if (distanceMeters <= 50.0) {
    riskLevel = "CRITICAL";
} else if (distanceMeters <= 100.0) {
    riskLevel = "WARNING";
} else {
    riskLevel = "NORMAL";
}

        String decision;

        if (riskLevel.equals("CRITICAL")) {
            decision = "EMERGENCY_BRAKE";
            getOs().stopNow(VehicleStopMode.STOP, 5 * TIME.SECOND);
        } else if (riskLevel.equals("WARNING")) {
            decision = "SLOW_DOWN";
            getOs().slowDown(5.0f, 5 * TIME.SECOND);
        } else {
            decision = "CONTINUE";
        }

getLog().infoSimTime(
        this,
        "ADITYA_V2V_DISTANCE"
                + " | Receiver=" + receiverName
                + " | Sender=" + senderName
                + " | Distance=" + String.format("%.2f", distanceMeters) + " m"
                + " | Risk=" + riskLevel
                + " | Decision=" + decision
);


}

    /**
     * Called when an acknowledgement is received.
     */
    @Override
    public void onAcknowledgementReceived(
            ReceivedAcknowledgement acknowledgedMessage) {
    }

    /**
     * Called when MOSAIC builds a CAM.
     *
     * We attach custom information to the CAM.
     */
    @Override
    public void onCamBuilding(CamBuilder camBuilder) {

        /*
         * Create custom data.
         */
        AdityaCamApp.MyComplexTaggedValue exampleContent =
                new AdityaCamApp.MyComplexTaggedValue();

        exampleContent.fooInt = 5;

        /*
         * Include the simulated vehicle name.
         */
        exampleContent.fooString =
                "Hello from "
                        + (
                        getOs().getVehicleData() != null
                                ? getOs().getVehicleData().getName()
                                : "unknown vehicle"
                );

        try {

            /*
             * Serialize custom data into bytes.
             */
            byte[] byteArray =
                    DEFAULT_OBJECT_SERIALIZATION.toBytes(
                            exampleContent
                    );

            /*
             * Attach the serialized data to the CAM.
             */
            camBuilder.userTaggedValue(byteArray);

        } catch (IOException ex) {

            getLog().error(
                    "Error during a serialization.",
                    ex
            );
        }
    }

    /**
     * Called after a V2X message has been transmitted.
     */
    @Override
    public void onMessageTransmitted(
            V2xMessageTransmission v2xMessageTransmission) {
    }

    /**
     * Called when the application shuts down.
     */
    @Override
    public void onShutdown() {

        getLog().infoSimTime(
                this,
                "Tear down"
        );
    }

    /**
     * Called whenever the vehicle state is updated.
     */
    @Override
    public void onVehicleUpdated(
            @Nullable VehicleData previousVehicleData,
            @Nonnull VehicleData updatedVehicleData) {
    }
}
