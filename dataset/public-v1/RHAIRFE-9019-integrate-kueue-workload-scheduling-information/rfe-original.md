# RHAIRFE-9019: Integrate Kueue Workload Scheduling Information in Workbenches Overview

**Priority:** Undefined
**Status:** Approved

## Description

## Summary

Extend the Red Hat OpenShift AI workbenches overview UI to display Kueue workload scheduling information, providing platform operators and data scientists with comprehensive visibility into workload queuing, resource allocation, and scheduling status.

## Background

The current workbenches overview displays basic workbench information including name, container image, size, and runtime status. However, when Kueue is deployed for workload management, users lack visibility into:

- Queue assignment and priority
- Resource quotas and consumption
- Workload scheduling status and position in queue
- Wait times and resource availability
- Queue-specific policies and limits

Brainstorming: GPUaaS brainstorming [internal reference removed]

UXD diagramming [internal reference removed]

## Business Justification

Kueue is a core component of the RHOAI platform for workload scheduling and GPU resource management. As enterprise customers adopt Kueue for multi-tenant GPU clusters, the lack of scheduling visibility in the workbenches UI creates a support burden -- users cannot determine why their workbenches are not starting, leading to support escalations that platform operators must triage manually. This feature directly supports the GPU-as-a-Service strategic investment by ensuring users can self-service their scheduling questions.

*[Author action needed: Add specific customer names, support ticket volumes, sales blockers, or competitive gaps that motivate this request. Even one named account or quantified support burden would strengthen this justification significantly.]*

## Problem Statement

Data scientists and platform operators need better visibility into workload scheduling when Kueue is managing distributed workloads. The current UI provides no indication of:

1. **Queue Status**: Which queue a workbench is assigned to
2. **Scheduling State**: Whether a workload is pending, admitted, or running
3. **Resource Constraints**: Available vs. requested resources
4. **Wait Information**: Position in queue and estimated wait time
5. **Policy Context**: Priority classes and preemption policies

## Proposed Solution

### **Core Requirements**

1. **Conditional Display**: Only show Kueue information when Kueue is deployed and enabled
2. **Queue Information Column**: Add queue name and status
3. **Scheduling Status**: Display workload admission status
4. **Resource Visibility**: Show requested vs. available resources
5. **Wait Time Indicators**: Queue position and estimated scheduling time

### **UI Enhancements**

#### **New Columns (when Kueue enabled)**

- **Queue**: Display assigned queue name with status indicator
- **Scheduling Status**: Admitted | Pending | Running | Suspended
- **Queue Position**: Position in queue (for pending workloads)
- **Resources**: Requested vs. available (CPU/GPU/Memory)

#### **Status Indicators**

- Admitted: Workload has been admitted and resources allocated
- Pending: Workload is queued waiting for resources
- Running: Workload is actively running
- Suspended: Workload has been suspended due to policy
- No Queue: Workbench not managed by Kueue

#### **Detailed View Enhancements**

- **Queue Details Panel**: Click to expand queue information
- **Resource Breakdown**: Detailed resource allocation view
- **Policy Information**: Priority class and preemption settings
- **Historical Data**: Previous queue wait times and patterns

## User Stories

### **As a Data Scientist**

- I want to see if my workbench is queued so I understand why it's not starting
- I want to know my position in the queue and estimated wait time
- I want to understand which queue my workbench is assigned to

### **As a Platform Operator**

- I want to see queue utilization across all workbenches
- I want to identify resource bottlenecks and scheduling issues
- I want to monitor queue policies and their effectiveness

### **As a Team Lead**

- I want to see my team's workbenches across different priority queues
- I want to understand resource allocation and usage patterns
- I want to optimize queue assignments for better throughput

## Success Criteria

1. **Visibility**: Users can see queue status for all workbenches
2. **Performance**: UI remains responsive with Kueue integration
3. **Usability**: Clear indicators when Kueue is not available
4. **Scalability**: Handles large numbers of queued workloads
5. **Integration**: Seamless experience with existing workbench workflows
